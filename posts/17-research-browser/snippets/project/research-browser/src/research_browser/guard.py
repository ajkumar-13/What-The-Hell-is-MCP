"""Where the browser may go.

Post 17. The address that a tool receives is only the first one that a browser
visits. Redirects, frames, scripts and images bring more, and a name can resolve
to another machine the second time somebody asks. So a check of the first
address cannot be the whole defence.

Two parts:

1. `require_web_address` refuses everything that is not http or https. A
   `file:` address never reaches the network, so no proxy would see it.
2. `GuardProxy` is a small proxy on 127.0.0.1, and Chromium sends its traffic
   through it. It looks up each name itself, refuses the request unless every
   address behind the name is public, and connects to an address that it has just
   checked. There is no second lookup in which the answer could change.

What it does not do: it judges the address and not the machine, so an internal
server with a public address passes. It does not know whether a public site is harmless, it
cannot see what travels inside an https connection, and it does not stop data
from leaving in a public address.

It connects directly. On a network that reaches the web only through a proxy of its
own, it finds no way out.
"""

from __future__ import annotations

import asyncio
import contextlib
import ipaddress
import logging
import socket
from collections.abc import Awaitable, Callable
from urllib.parse import urlsplit

log = logging.getLogger("research-browser.guard")

CONNECT_SECONDS = 10
MAX_HEAD_BYTES = 64 * 1024
REFUSED = "Not a public address"
NO_CONNECTION = "No connection"
NAT64 = ipaddress.ip_network("64:ff9b::/96")
PUBLIC_IPV6 = ipaddress.ip_network("2000::/3")  # all of it lies in here


class AddressRefused(ValueError):
    """Raised for an address that this server does not visit."""


def require_web_address(url: str) -> None:
    """Refuse everything except http and https with a host name."""
    try:
        parts = urlsplit(url)
        host = parts.hostname
    except ValueError as exc:
        raise AddressRefused(f"this is not a valid address: {exc}") from exc
    if parts.scheme not in ("http", "https") or not host:
        raise AddressRefused("only http and https addresses are allowed")


def is_public(address: str) -> bool:
    """Is this IP address one that the whole internet can reach?"""
    ip = ipaddress.ip_address(address.split("%")[0])
    if isinstance(ip, ipaddress.IPv6Address):
        # Several IPv6 forms carry an IPv4 address inside. Judge that one.
        if ip.ipv4_mapped is not None:
            ip = ip.ipv4_mapped
        elif ip in NAT64:
            ip = ipaddress.IPv4Address(int(ip) & 0xFFFFFFFF)
        elif ip.sixtofour is not None or ip.teredo is not None:
            return False
        elif ip not in PUBLIC_IPV6:
            return False
    return ip.is_global and not ip.is_multicast


async def resolve(host: str, port: int) -> list[str]:
    """Every address behind a name, in the order the system prefers."""
    loop = asyncio.get_running_loop()
    infos = await loop.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    return [info[4][0] for info in infos]


class GuardProxy:
    """An HTTP proxy that connects to public addresses only."""

    def __init__(
        self,
        *,
        resolver: Callable[[str, int], Awaitable[list[str]]] = resolve,
        allow: Callable[[str], bool] = is_public,
    ) -> None:
        self._resolve = resolver
        self._allow = allow
        self._server: asyncio.Server | None = None
        self._tasks: set[asyncio.Task] = set()

    @property
    def url(self) -> str:
        if self._server is None:
            raise RuntimeError("the guard is not running")
        return f"http://127.0.0.1:{self._server.sockets[0].getsockname()[1]}"

    async def start(self) -> None:
        self._server = await asyncio.start_server(
            self._serve, "127.0.0.1", 0, limit=MAX_HEAD_BYTES
        )

    async def close(self) -> None:
        if self._server is None:
            return
        self._server.close()
        for task in list(self._tasks):
            task.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)
        self._server = None

    async def _connect(self, host: str, port: int):
        addresses = await self._resolve(host, port)
        # One internal address is enough to refuse the name.
        if not addresses or not all(self._allow(a) for a in addresses):
            raise AddressRefused(f"{host} is not a public address")
        error: Exception | None = None
        for address in dict.fromkeys(addresses):
            try:
                return await asyncio.wait_for(
                    asyncio.open_connection(address, port), CONNECT_SECONDS
                )
            except (OSError, asyncio.TimeoutError) as exc:
                error = exc
        raise OSError(f"no connection to {host}") from error

    async def _serve(
        self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter
    ) -> None:
        task = asyncio.current_task()
        self._tasks.add(task)
        upstream: asyncio.StreamWriter | None = None
        try:
            head = await reader.readuntil(b"\r\n\r\n")
            method, target, version = head.split(b"\r\n", 1)[0].decode("latin-1").split()
            tunnel = method == "CONNECT"
            parts = urlsplit(f"//{target}" if tunnel else target)
            if not parts.hostname:
                raise ValueError("no host in the request")
            port = parts.port or (443 if tunnel else 80)
            try:
                incoming, upstream = await self._connect(parts.hostname, port)
            except AddressRefused as exc:
                log.warning("refused: %s", exc)
                await _answer(writer, f"403 {REFUSED}")
                return
            except OSError as exc:
                log.info("no connection: %s", exc)
                await _answer(writer, f"502 {NO_CONNECTION}")
                return
            if tunnel:
                writer.write(b"HTTP/1.1 200 Connection established\r\n\r\n")
            else:
                path = "/" + target.partition("//")[2].partition("/")[2]
                upstream.write(_rewrite_head(head, method, path, version))
            await _relay(reader, upstream, incoming, writer)
        except (
            asyncio.IncompleteReadError,
            asyncio.LimitOverrunError,
            OSError,
            ValueError,
        ) as exc:
            log.debug("guard connection ended: %r", exc)
        finally:
            self._tasks.discard(task)
            for stream in (upstream, writer):
                if stream is not None:
                    stream.close()


def _rewrite_head(head: bytes, method: str, path: str, version: str) -> bytes:
    """The same request for the website: its own path, one request per connection."""
    lines = head[:-4].split(b"\r\n")[1:]
    kept = [
        line
        for line in lines
        if line.split(b":", 1)[0].strip().lower()
        not in (b"connection", b"proxy-connection", b"proxy-authorization")
    ]
    first = f"{method} {path} {version}".encode("latin-1")
    return b"\r\n".join([first, *kept, b"Connection: close"]) + b"\r\n\r\n"


async def _answer(writer: asyncio.StreamWriter, status: str) -> None:
    body = f"The research browser's guard did not pass this request on: {status}\n".encode()
    writer.write(
        f"HTTP/1.1 {status}\r\nContent-Type: text/plain\r\n"
        f"Content-Length: {len(body)}\r\nConnection: close\r\n\r\n".encode() + body
    )
    with contextlib.suppress(OSError):
        await writer.drain()


async def _relay(reader, upstream, incoming, writer) -> None:
    """Copy both directions until one side has finished."""

    async def copy(source: asyncio.StreamReader, sink: asyncio.StreamWriter) -> None:
        with contextlib.suppress(OSError):
            while data := await source.read(64 * 1024):
                sink.write(data)
                await sink.drain()

    up = asyncio.ensure_future(copy(reader, upstream))
    down = asyncio.ensure_future(copy(incoming, writer))
    try:
        await asyncio.wait({up, down}, return_when=asyncio.FIRST_COMPLETED)
    finally:
        up.cancel()
        down.cancel()
        await asyncio.gather(up, down, return_exceptions=True)
