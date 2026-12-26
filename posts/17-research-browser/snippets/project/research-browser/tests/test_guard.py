"""The guard between the browser and the network. Loopback only, and no real names.

A small website on 127.0.0.1 plays both parts. For a guard with the normal rule it is
an internal machine, which must never be reached. For a guard whose rule is replaced it
is a public one, so that the ordinary path is tested too.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, nullcontext
from types import SimpleNamespace
from urllib.parse import urlsplit

import pytest

from research_browser.browser import PlaywrightFetcher
from research_browser.guard import (
    NO_CONNECTION,
    REFUSED,
    AddressRefused,
    GuardProxy,
    is_public,
    require_web_address,
)


@pytest.mark.parametrize(
    "url", ["http://example.com/a", "https://example.com:8443/", "HTTPS://EXAMPLE.COM"]
)
def test_web_addresses_pass(url: str) -> None:
    require_web_address(url)


@pytest.mark.parametrize(
    "url",
    ["file:///etc/passwd", "view-source:http://a.b", "javascript:1", "", "http://", "//a.b/c", "http://[::1"],
)
def test_other_addresses_are_refused(url: str) -> None:
    with pytest.raises(AddressRefused):
        require_web_address(url)


@pytest.mark.parametrize("address", ["93.184.215.14", "2606:4700::6810:85e5", "64:ff9b::5db8:d70e"])
def test_public_addresses(address: str) -> None:
    assert is_public(address)


@pytest.mark.parametrize(
    "address",
    [
        "127.0.0.1",
        "0.0.0.0",
        "10.1.2.3",
        "172.16.0.1",
        "192.168.1.1",
        "169.254.169.254",
        "100.64.0.1",
        "224.0.0.1",
        "255.255.255.255",
        "::1",
        "::",
        "fe80::1%eth0",
        "fd00::1",
        "ff02::1",
        "::ffff:127.0.0.1",
        "64:ff9b::7f00:1",
        "2002:7f00:1::",
        "::7f00:1",
        "::ffff:0:7f00:1",
        "fec0::1",
    ],
)
def test_internal_addresses(address: str) -> None:
    assert not is_public(address)


class Website:
    """Answers one request for each connection and remembers what it was sent."""

    def __init__(self) -> None:
        self.requests: list[bytes] = []
        self.port = 0

    async def answer(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        self.requests.append(await reader.readuntil(b"\r\n\r\n"))
        writer.write(b"HTTP/1.1 200 OK\r\nContent-Length: 5\r\n\r\nhello")
        await writer.drain()
        writer.close()


@asynccontextmanager
async def running(guard: GuardProxy) -> AsyncIterator[Website]:
    site = Website()
    server = await asyncio.start_server(site.answer, "127.0.0.1", 0)
    site.port = server.sockets[0].getsockname()[1]
    await guard.start()
    try:
        yield site
    finally:
        await guard.close()
        server.close()


async def ask(guard: GuardProxy, request: str, then: str = "") -> bytes:
    """Send one request to the proxy, and return all that comes back."""
    parts = urlsplit(guard.url)
    reader, writer = await asyncio.open_connection(parts.hostname, parts.port)
    writer.write(request.encode())
    answer = b""
    if then:
        answer = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), 10)
        writer.write(then.encode())
    answer += await asyncio.wait_for(reader.read(), 10)
    writer.close()
    return answer


def names(**table: list[str]):
    async def resolver(host: str, port: int) -> list[str]:
        return table[host.split(".")[0]]

    return resolver


@pytest.mark.parametrize("method", ["GET", "CONNECT"])
@pytest.mark.parametrize("behind", [["127.0.0.1"], ["93.184.215.14", "127.0.0.1"]])
async def test_a_harmless_name_for_an_internal_machine_is_refused(
    method: str, behind: list[str]
) -> None:
    guard = GuardProxy(resolver=names(harmless=behind))
    async with running(guard) as site:
        where = f"harmless.test:{site.port}"
        target = where if method == "CONNECT" else f"http://{where}/"
        answer = await ask(guard, f"{method} {target} HTTP/1.1\r\nHost: {where}\r\n\r\n")

    assert answer.startswith(b"HTTP/1.1 403 Not a public address")
    assert site.requests == []


async def test_the_name_is_looked_up_once_and_that_address_is_used() -> None:
    lookups: list[str] = []

    async def changing(host: str, port: int) -> list[str]:
        lookups.append(host)
        # A second lookup would get another answer.
        return ["127.0.0.1"] if len(lookups) == 1 else ["127.0.0.2"]

    guard = GuardProxy(resolver=changing, allow=lambda ip: ip == "127.0.0.1")
    async with running(guard) as site:
        answer = await ask(
            guard, f"GET http://site.test:{site.port}/ HTTP/1.1\r\nHost: site.test\r\n\r\n"
        )

    assert answer.endswith(b"hello")
    assert lookups == ["site.test"]


@pytest.mark.parametrize("path", ["/", "/a?", "/a//b?c=http://d.e/f"])
async def test_the_path_arrives_unchanged(path: str) -> None:
    guard = GuardProxy(resolver=names(site=["127.0.0.1"]), allow=lambda ip: True)
    async with running(guard) as site:
        await ask(guard, f"GET http://site.test:{site.port}{path} HTTP/1.1\r\n\r\n")

    assert site.requests[0].startswith(f"GET {path} HTTP/1.1\r\n".encode())


async def test_the_website_gets_an_ordinary_request() -> None:
    guard = GuardProxy(resolver=names(site=["127.0.0.1"]), allow=lambda ip: True)
    async with running(guard) as site:
        await ask(
            guard,
            f"GET http://site.test:{site.port}/a/b?c=1 HTTP/1.1\r\nHost: site.test\r\n"
            "Proxy-Connection: keep-alive\r\nAccept: text/html\r\n\r\n",
        )

    assert site.requests == [
        b"GET /a/b?c=1 HTTP/1.1\r\nHost: site.test\r\nAccept: text/html\r\n"
        b"Connection: close\r\n\r\n"
    ]


async def test_a_tunnel_carries_bytes_both_ways() -> None:
    guard = GuardProxy(resolver=names(site=["127.0.0.1"]), allow=lambda ip: True)
    async with running(guard) as site:
        answer = await ask(
            guard,
            f"CONNECT site.test:{site.port} HTTP/1.1\r\n\r\n",
            then="GET /inside HTTP/1.1\r\n\r\n",
        )

    assert answer.startswith(b"HTTP/1.1 200 ")
    assert answer.endswith(b"hello")
    assert site.requests == [b"GET /inside HTTP/1.1\r\n\r\n"]


async def test_a_site_that_does_not_answer_is_no_success() -> None:
    guard = GuardProxy(resolver=names(site=["127.0.0.1"]), allow=lambda ip: True)
    async with running(guard) as site:
        pass
    async with running(guard):
        answer = await ask(guard, f"GET http://site.test:{site.port}/ HTTP/1.1\r\n\r\n")

    assert answer.startswith(b"HTTP/1.1 502 ")


@pytest.mark.parametrize("junk", ["nonsense\r\n\r\n", "GET /no-host HTTP/1.1\r\n\r\n"])
async def test_nonsense_gets_no_answer(junk: str) -> None:
    guard = GuardProxy(resolver=names())
    async with running(guard):
        assert await ask(guard, junk) == b""


class _Page:
    """A stand-in for Playwright's page that has loaded one document."""

    main_frame = "main"

    def __init__(self, url: str, status: int, reason: str) -> None:
        self.url = url
        self.closed = False
        self.context = self
        self._response = SimpleNamespace(
            status=status,
            status_text=reason,
            frame="main",
            request=SimpleNamespace(is_navigation_request=lambda: True),
        )

    def on(self, event: str, remember) -> None:
        if event == "response":
            remember(self._response)

    async def close(self) -> None:
        self.closed = True


@pytest.mark.parametrize(
    ("url", "status", "reason", "error"),
    [
        ("http://a.test/", 403, REFUSED, AddressRefused),
        ("http://a.test/", 502, NO_CONNECTION, ConnectionError),
        # A script led to a dead https address. The page before it was fine.
        ("chrome-error://chromewebdata/", 200, "OK", ConnectionError),
        ("http://a.test/", 200, "OK", None),
        ("http://a.test/", 502, "Bad Gateway", None),  # the website's own answer
    ],
)
async def test_an_address_that_was_not_opened_is_no_page(url, status, reason, error) -> None:
    page = _Page(url, status, reason)

    async def new_page(**_kwargs):
        return page

    fetcher = PlaywrightFetcher()
    fetcher._browser = SimpleNamespace(new_page=new_page, is_connected=lambda: True)
    with pytest.raises(error) if error else nullcontext():
        async with fetcher._page() as (_page, last):
            assert last["status"] == status
    assert page.closed
