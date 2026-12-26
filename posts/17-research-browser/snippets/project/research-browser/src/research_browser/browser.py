"""Headless browsing.

Post 17. A single Chromium process, a fresh page per call, started and stopped
by the server's lifespan.

Two design decisions carry the rest of the file:

1. **The fetcher is a Protocol, not a class the tools import directly.** Every
   tool asks `browser.require()` for whatever fetcher is installed. The real
   one drives Playwright; the test suite installs one that reads saved HTML off
   disk. Nothing in `tools.py` or `research.py` knows the difference, and no
   test needs a network, a browser binary, or a running site.

2. **Playwright is imported lazily, inside `start()`.** Importing this module
   must not require the package, because installing it is only half the job:
   the browser is a separate, large download. A server that cannot import its
   own modules cannot even tell you what is missing.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import struct
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any, Callable, Protocol

from .guard import NO_CONNECTION, REFUSED, AddressRefused, GuardProxy

log = logging.getLogger("research-browser.browser")

DEFAULT_TIMEOUT_MS = 30_000
VIEWPORT_WIDTH = 1280
VIEWPORT_HEIGHT = 720

# Waiting for "networkidle" means waiting for analytics beacons and long-polling
# sockets that may never go quiet. "domcontentloaded" plus a short settle does
# not depend on that. How long the settle has to be depends on the page.
DEFAULT_WAIT_UNTIL = "domcontentloaded"
SETTLE_SECONDS = 0.5

# How long a page may take to close. A page whose script never ends does not answer.
CLOSE_SECONDS = 5


class BrowserUnavailable(RuntimeError):
    """Raised when no fetcher is installed, or Playwright cannot be started."""


@dataclass
class PageResult:
    """One fetched page, before any extraction has happened.

    `url` is the address where the browser ended up, which need not be the one
    that was asked for.
    """

    url: str
    title: str
    html: str
    status: int | None


@dataclass
class ScreenshotResult:
    """A PNG capture. Raw bytes, not base64 -- encoding is the caller's problem.

    The size is read from the picture itself, so no fetcher can report another.
    """

    url: str
    png: bytes
    status: int | None = None

    @property
    def width(self) -> int:
        return self._size()[0]

    @property
    def height(self) -> int:
        return self._size()[1]

    def _size(self) -> tuple[int, int]:
        # A PNG starts with eight fixed bytes, then the IHDR chunk: its length,
        # its name, and the width and the height as four bytes each.
        return struct.unpack(">II", self.png[16:24])


class PageFetcher(Protocol):
    """What the rest of the server needs from a browser.

    Deliberately small. Anything that can produce HTML for a URL and a PNG for a
    URL can stand in here, which is what makes the server testable offline.
    """

    name: str

    async def fetch(
        self,
        url: str,
        *,
        wait_until: str = DEFAULT_WAIT_UNTIL,
        timeout_ms: int = DEFAULT_TIMEOUT_MS,
    ) -> PageResult: ...

    async def screenshot(
        self,
        url: str,
        *,
        full_page: bool = False,
        timeout_ms: int = DEFAULT_TIMEOUT_MS,
    ) -> ScreenshotResult: ...

    async def close(self) -> None: ...


class PlaywrightFetcher:
    """The real thing: one Chromium, one page per call, all traffic through the guard."""

    name = "playwright-chromium"

    def __init__(self, headless: bool = True, guard: GuardProxy | None = None) -> None:
        self._headless = headless
        self._guard = guard or GuardProxy()
        self._playwright: Any = None
        self._browser: Any = None
        self._restarting = asyncio.Lock()
        self._closing: set[asyncio.Task] = set()

    async def start(self) -> None:
        if self._browser is not None:
            return
        try:
            # Lazy on purpose -- see the module docstring.
            from playwright.async_api import async_playwright
        except ImportError as exc:  # pragma: no cover - depends on the install
            raise BrowserUnavailable(
                "playwright is not installed. Run `uv sync` and then "
                "`uv run playwright install chromium`."
            ) from exc

        try:
            await self._guard.start()
            self._playwright = await async_playwright().start()
            self._browser = await self._playwright.chromium.launch(
                headless=self._headless,
                # Chromium leaves 127.0.0.1 out of a proxy by default. The rule
                # "<-loopback>" takes that exception back.
                proxy={"server": self._guard.url, "bypass": "<-loopback>"},
                # WebRTC would otherwise send UDP past the proxy.
                args=[
                    "--force-webrtc-ip-handling-policy=disable_non_proxied_udp",
                    # A page may not open windows, or it could open hundreds.
                    "--block-new-web-contents",
                ],
            )
        except Exception as exc:  # pragma: no cover - depends on the install
            await self.close()
            raise BrowserUnavailable(
                "could not launch Chromium. The Python package installs the "
                "bindings, not the browser: run `playwright install chromium` "
                f"(and `playwright install-deps` on Linux). Original error: {exc}"
            ) from exc

        log.info("chromium launched (headless=%s)", self._headless)

    async def close(self) -> None:
        browser, self._browser = self._browser, None
        playwright, self._playwright = self._playwright, None
        # A crashed browser cannot say goodbye. That must not keep us from the rest.
        if browser is not None:
            with contextlib.suppress(Exception):
                await browser.close()
        if playwright is not None:
            with contextlib.suppress(Exception):
                await playwright.stop()
        await self._guard.close()
        log.info("chromium stopped")

    async def _living_browser(self) -> Any:
        """The browser, started again if it has crashed."""
        # Calls that come at the same time wait here, so that one of them starts it.
        async with self._restarting:
            if self._browser is None or not self._browser.is_connected():
                log.warning("the browser is gone; starting it again")
                await self.close()
                await self.start()
            return self._browser

    def _close_page(self, page: Any) -> asyncio.Task:
        """Close a page in a task of its own, which a cancelled call does not end."""

        async def close() -> None:
            try:
                await asyncio.wait_for(page.close(), CLOSE_SECONDS)
            except asyncio.TimeoutError:
                log.warning("a page did not close within %d s", CLOSE_SECONDS)

        task = asyncio.ensure_future(close())
        self._closing.add(task)  # asyncio itself keeps no firm hold on a task
        task.add_done_callback(self._closing.discard)
        return task

    def _close_when_open(self, opening: asyncio.Future) -> None:
        if not opening.cancelled() and opening.exception() is None:
            self._close_page(opening.result())

    @contextlib.asynccontextmanager
    async def _page(self) -> AsyncIterator[tuple[Any, dict[str, Any]]]:
        """One fresh page, and what is known of the last document it loaded."""
        browser = await self._living_browser()
        opening = asyncio.ensure_future(
            browser.new_page(
                viewport={"width": VIEWPORT_WIDTH, "height": VIEWPORT_HEIGHT}
            )
        )
        try:
            page = await asyncio.shield(opening)
        except asyncio.CancelledError:
            # Chromium opens the tab all the same. Close it as soon as it is there.
            opening.add_done_callback(self._close_when_open)
            raise
        except Exception:
            # Playwright's own process may be gone, and then `is_connected` does not
            # notice it. Without a browser here, the next call starts a new one.
            if self._browser is browser:
                self._browser = None
            raise
        last: dict[str, Any] = {}

        def remember(response: Any) -> None:
            request = response.request
            if request.is_navigation_request() and response.frame == page.main_frame:
                last["status"] = response.status
                last["reason"] = response.status_text

        page.on("response", remember)

        # A script that plays a Ctrl-click still gets its tab. Closing the page
        # closes its context, and with it every tab that came from there.
        extra_tabs: list[Any] = []

        def give_up(tab: Any) -> None:
            extra_tabs.append(tab)
            if len(extra_tabs) == 1:
                self._close_page(page)

        page.context.on("page", give_up)
        try:
            try:
                yield page, last
            except Exception as exc:
                if extra_tabs:
                    raise RuntimeError("the page opened tabs of its own") from exc
                raise
            # The guard's own answer is neither a page nor a picture of one.
            if last.get("reason") == REFUSED:
                raise AddressRefused(f"{page.url} is not a public address")
            if last.get("reason") == NO_CONNECTION:
                raise ConnectionError(f"no connection to {page.url}")
            # Chromium's own error page, after a script led to a dead or a
            # refused address. The status of the page before says nothing here.
            if page.url.startswith("chrome-error:"):
                raise ConnectionError("the page led to an address that could not be opened")
        finally:
            # A page that is not closed is a tab that never goes away. In a
            # server that runs for a long time, that is a memory leak.
            await asyncio.shield(self._close_page(page))

    async def fetch(
        self,
        url: str,
        *,
        wait_until: str = DEFAULT_WAIT_UNTIL,
        timeout_ms: int = DEFAULT_TIMEOUT_MS,
    ) -> PageResult:
        async with self._page() as (page, last):
            await page.goto(url, wait_until=wait_until, timeout=timeout_ms)
            # Client-rendered pages build their document after
            # domcontentloaded. Half a second is a guess: a page that needs
            # longer comes back incomplete. `timeout_ms` covers goto() only;
            # the tools put a limit around the whole call.
            await asyncio.sleep(SETTLE_SECONDS)
            html = await page.content()
            title = await page.title()
            log.info("fetched %s (%d bytes of HTML)", url, len(html))
            return PageResult(
                url=page.url,
                title=title,
                html=html,
                status=last.get("status"),
            )

    async def screenshot(
        self,
        url: str,
        *,
        full_page: bool = False,
        timeout_ms: int = DEFAULT_TIMEOUT_MS,
    ) -> ScreenshotResult:
        async with self._page() as (page, last):
            await page.goto(url, wait_until="load", timeout=timeout_ms)
            await asyncio.sleep(SETTLE_SECONDS)
            png = await page.screenshot(full_page=full_page)
            log.info("screenshot of %s (%d bytes of PNG)", url, len(png))
            return ScreenshotResult(url=page.url, png=png, status=last.get("status"))


class BrowserSession:
    """Holds whichever fetcher this process is using.

    The injection point. `use()` installs a fetcher and makes `start()` a no-op,
    which is how the tests drive the real protocol path with saved HTML.
    """

    def __init__(self, factory: Callable[[], PageFetcher] | None = None) -> None:
        self._factory = factory or (lambda: PlaywrightFetcher())
        self._fetcher: PageFetcher | None = None
        self._owns_fetcher = False

    def use(self, fetcher: PageFetcher) -> None:
        """Install a fetcher. The session will not start or stop this one."""
        self._fetcher = fetcher
        self._owns_fetcher = False

    def require(self) -> PageFetcher:
        if self._fetcher is None:
            raise BrowserUnavailable(
                "no browser is running. The server's lifespan starts one; if "
                "you are calling this outside a session, install a fetcher "
                "with browser.use(...)."
            )
        return self._fetcher

    async def start(self) -> None:
        """Launch the browser, unless a fetcher was already injected."""
        if self._fetcher is not None:
            return
        fetcher = self._factory()
        start = getattr(fetcher, "start", None)
        if start is not None:
            await start()
        self._fetcher = fetcher
        self._owns_fetcher = True

    async def stop(self) -> None:
        """Close the browser, but only the one this session created."""
        if self._fetcher is not None and self._owns_fetcher:
            await self._fetcher.close()
        if self._owns_fetcher:
            self._fetcher = None
            self._owns_fetcher = False


# Module-level singleton. One Chromium per server process.
browser = BrowserSession()
