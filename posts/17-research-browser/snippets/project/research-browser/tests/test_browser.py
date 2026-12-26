"""The real fetcher, with a stand-in for Playwright: launch, crash, cancelled calls."""

from __future__ import annotations

import asyncio
import sys
from types import ModuleType, SimpleNamespace

import pytest

from research_browser import browser as browser_module
from research_browser.browser import PlaywrightFetcher


class FakeBrowser:
    def __init__(self) -> None:
        self.alive = self.connected = True
        self.tabs: list[FakePage] = []

    def is_connected(self) -> bool:
        return self.connected

    async def new_page(self, **_: object) -> FakePage:
        await asyncio.sleep(0.05)
        if not self.alive:
            raise RuntimeError("browser has been closed")
        page = FakePage(self)
        self.tabs.append(page)
        return page

    async def close(self) -> None:
        if not self.alive:
            raise RuntimeError("connection closed")
        self.alive = False


class FakePage:
    main_frame = "main"
    url = "http://a.test/"
    close_seconds = 0.01
    extra_tabs = 0

    def __init__(self, browser: FakeBrowser) -> None:
        self.browser = browser
        self.context = self
        self.handlers: dict = {}

    def on(self, event: str, handler) -> None:
        self.handlers[event] = handler

    async def goto(self, *_: object, **__: object) -> None:
        for _ in range(self.extra_tabs):
            self.handlers["page"]("another tab")
        await asyncio.sleep(0.05)
        if self not in self.browser.tabs:
            raise RuntimeError("target closed")

    async def content(self) -> str:
        return "<p>text</p>"

    async def title(self) -> str:
        return "Title"

    async def close(self) -> None:
        await asyncio.sleep(self.close_seconds)
        if self in self.browser.tabs:
            self.browser.tabs.remove(self)


@pytest.fixture
def launches(monkeypatch: pytest.MonkeyPatch) -> list[tuple[dict, FakeBrowser]]:
    """Every launch: its arguments, and the browser that it gave."""
    seen: list[tuple[dict, FakeBrowser]] = []

    async def launch(**arguments: object) -> FakeBrowser:
        await asyncio.sleep(0.01)
        seen.append((arguments, FakeBrowser()))
        return seen[-1][1]

    async def nothing() -> None: ...

    async def start() -> SimpleNamespace:
        return SimpleNamespace(chromium=SimpleNamespace(launch=launch), stop=nothing)

    api = ModuleType("playwright.async_api")
    api.async_playwright = lambda: SimpleNamespace(start=start)
    monkeypatch.setitem(sys.modules, "playwright", ModuleType("playwright"))
    monkeypatch.setitem(sys.modules, "playwright.async_api", api)
    return seen


async def test_chromium_gets_no_way_past_the_guard(launches) -> None:
    fetcher = PlaywrightFetcher()
    await fetcher.start()
    [(arguments, _)] = launches

    # Without the proxy no address is checked, and without "<-loopback>" those on
    # this machine are not. WebRTC would go past both.
    assert arguments["proxy"] == {"server": fetcher._guard.url, "bypass": "<-loopback>"}
    assert "--force-webrtc-ip-handling-policy=disable_non_proxied_udp" in arguments["args"]
    await fetcher.close()


async def test_a_crashed_browser_is_started_again_once(launches) -> None:
    fetcher = PlaywrightFetcher()
    await fetcher.start()
    launches[0][1].alive = launches[0][1].connected = False

    pages = await asyncio.gather(*(fetcher.fetch("http://a.test/") for _ in range(3)))

    assert [page.html for page in pages] == ["<p>text</p>"] * 3
    assert len(launches) == 2
    # The new browser is behind a guard too, and behind the one that is running.
    assert launches[1][0]["proxy"]["server"] == fetcher._guard.url
    await fetcher.close()


async def test_a_browser_that_opens_no_tab_is_replaced(launches) -> None:
    """The process between us and Chromium has died, and `is_connected` is still true."""
    fetcher = PlaywrightFetcher()
    await fetcher.start()
    launches[0][1].alive = False

    with pytest.raises(RuntimeError, match="has been closed"):
        await fetcher.fetch("http://a.test/")
    assert (await fetcher.fetch("http://a.test/")).title == "Title"
    assert len(launches) == 2
    await fetcher.close()


async def test_a_page_may_not_open_windows(launches) -> None:
    fetcher = PlaywrightFetcher()
    await fetcher.start()
    assert "--block-new-web-contents" in launches[0][0]["args"]
    await fetcher.close()


async def test_a_page_that_gets_more_tabs_all_the_same_is_closed(
    launches, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(FakePage, "extra_tabs", 3)
    fetcher = PlaywrightFetcher()
    await fetcher.start()

    with pytest.raises(RuntimeError, match="opened tabs of its own"):
        await fetcher.fetch("http://a.test/")
    assert launches[0][1].tabs == []
    await fetcher.close()


async def test_a_call_that_is_cancelled_while_its_page_closes_leaves_no_tab(
    launches, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(browser_module, "SETTLE_SECONDS", 0)
    monkeypatch.setattr(FakePage, "close_seconds", 0.5)
    fetcher = PlaywrightFetcher()
    await fetcher.start()
    call = asyncio.create_task(fetcher.fetch("http://a.test/"))
    while not fetcher._closing:
        await asyncio.sleep(0.01)
    call.cancel()
    with pytest.raises(asyncio.CancelledError):
        await call
    await asyncio.sleep(0.7)

    assert launches[0][1].tabs == []
    await fetcher.close()


async def test_a_page_that_does_not_close_holds_nobody_up(
    launches, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(browser_module, "CLOSE_SECONDS", 0.05)
    monkeypatch.setattr(FakePage, "close_seconds", 3600)
    fetcher = PlaywrightFetcher()
    await fetcher.start()

    page = await asyncio.wait_for(fetcher.fetch("http://a.test/"), 10)
    assert page.title == "Title"
    await fetcher.close()


@pytest.mark.parametrize("seconds", [0, 0.02, 0.1])
async def test_a_cancelled_call_leaves_no_tab_open(launches, seconds: float) -> None:
    fetcher = PlaywrightFetcher()
    await fetcher.start()
    call = asyncio.create_task(fetcher.fetch("http://a.test/"))
    await asyncio.sleep(seconds)
    call.cancel()
    with pytest.raises(asyncio.CancelledError):
        await call
    await asyncio.sleep(0.2)

    assert launches[0][1].tabs == []
    await fetcher.close()
