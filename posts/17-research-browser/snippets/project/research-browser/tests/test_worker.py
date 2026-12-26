"""Extraction in processes of its own: these tests start real workers.

`isolated_server` normally keeps extraction inside the test's process. Here the
fixture `real_workers` takes that back.
"""

from __future__ import annotations

import asyncio
import io
import json
import signal
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from mcp import Client

from conftest import ARTICLE_URL, FixtureFetcher
from research_browser import extract as extract_module
from research_browser import mcp, tools
from research_browser.browser import PageResult, browser
from research_browser.extract import extract
from research_browser.worker import ExtractionWorkers

# The converter of the fallback needs far more than two seconds for this.
SPACES = "<html><body><pre>a" + " " * 60_000 + "b</pre></body></html>"


async def test_a_worker_gives_the_same_answer_and_stays_for_the_next_page(
    real_workers: ExtractionWorkers, article_html: str
) -> None:
    html = article_html.replace("</h1>", " \u2013 \u4f1a\u5834</h1>", 1)
    await real_workers.start()
    [worker] = real_workers._idle
    for _ in range(2):
        answer = await real_workers.run(html, url=ARTICLE_URL, title="caf\u00e9")
        assert answer == extract(html, url=ARTICLE_URL, title="caf\u00e9")
    assert real_workers._idle == [worker]

    await real_workers.stop()
    assert worker.returncode is not None


async def test_a_long_page_comes_back_whole(real_workers: ExtractionWorkers) -> None:
    """Its answer is one line, and far longer than asyncio's usual limit for a line."""
    html = "".join(f"<p>Paragraph number {n} says something.</p>" for n in range(10_000))
    answer = await real_workers.run(html, url="", title="")
    assert "number 0 " in answer.text and "number 9999 " in answer.text
    await real_workers.stop()


async def test_a_page_that_never_finishes_extracting_freezes_nothing(
    real_workers: ExtractionWorkers, monkeypatch: pytest.MonkeyPatch
) -> None:
    class Spaces(FixtureFetcher):
        async def fetch(self, url: str, **_: object) -> PageResult:
            return PageResult(url, "Title", SPACES, 200)

    async with Client(mcp) as c:
        await c.call_tool("browse_url", {"url": ARTICLE_URL})
        [worker] = real_workers._idle

        browser.use(Spaces())
        monkeypatch.setattr(tools, "PAGE_SECONDS", 2)
        busy = asyncio.create_task(c.call_tool("browse_url", {"url": "https://example.com/s"}))
        await asyncio.sleep(0.5)
        started = time.perf_counter()
        await c.call_tool("get_cache_stats", {})
        assert time.perf_counter() - started < 1
        result = await busy

        assert result.is_error is True
        assert "not finished after 2 seconds" in result.content[0].text
        await asyncio.wait_for(worker.wait(), 10)

        browser.use(FixtureFetcher())
        monkeypatch.undo()
        result = await c.call_tool("browse_url", {"url": ARTICLE_URL, "use_cache": False})
        assert result.structured_content["word_count"] > 600


async def test_the_workers_end_with_the_server(real_workers: ExtractionWorkers) -> None:
    async with Client(mcp):
        [worker] = real_workers._idle
        assert worker.returncode is None
    assert worker.returncode is not None


async def test_a_worker_whose_server_has_died_ends_itself(
    real_workers: ExtractionWorkers,
) -> None:
    await real_workers.start()
    [worker] = real_workers._idle
    worker.stdin.close()
    assert await asyncio.wait_for(worker.wait(), 20) == 0
    await real_workers.stop()


async def test_a_worker_that_breaks_down_is_replaced(
    real_workers: ExtractionWorkers,
) -> None:
    broken = "<p>\ud800</p>"  # half a character, which cannot be counted in bytes
    with pytest.raises(RuntimeError, match="broke down"):
        await real_workers.run(broken, url="", title="")
    assert (await real_workers.run("<p>ok</p>", url="", title="")).text == "ok"
    await real_workers.stop()


async def test_an_idle_worker_that_has_died_is_not_used(
    real_workers: ExtractionWorkers,
) -> None:
    await real_workers.start()
    [worker] = real_workers._idle
    worker.kill()
    await worker.wait()
    assert (await real_workers.run("<p>ok</p>", url="", title="")).text == "ok"
    await real_workers.stop()


def test_a_busy_worker_without_a_server_ends_itself() -> None:
    folder = str(Path(extract_module.__file__).parent)
    code = "import sys; sys.path.insert(0, sys.argv[1]); import extract; extract.serve(1)"
    worker = subprocess.Popen(
        [sys.executable, "-c", code, folder], stdin=subprocess.PIPE, stderr=subprocess.PIPE
    )
    # Nobody waits for the answer, and nobody ends the worker.
    worker.stdin.write(json.dumps({"html": SPACES}).encode() + b"\n")
    worker.stdin.flush()
    try:
        assert worker.wait(12) == 1
        assert b"Timeout" in worker.stderr.read()
    finally:
        worker.kill()
        worker.communicate()


def test_the_alarm_of_a_worker_ends_with_the_page() -> None:
    folder = str(Path(extract_module.__file__).parent)
    code = "import sys; sys.path.insert(0, sys.argv[1]); import extract; extract.serve(3)"
    worker = subprocess.Popen(
        [sys.executable, "-c", code, folder], stdin=subprocess.PIPE, stdout=subprocess.PIPE
    )
    try:
        worker.stdin.write(json.dumps({"html": "<p>ok</p>"}).encode() + b"\n")
        worker.stdin.flush()
        assert b"ok" in worker.stdout.readline()
        # Longer than the three seconds that one page may take.
        time.sleep(4)
        assert worker.poll() is None
    finally:
        worker.kill()
        worker.communicate()


def test_ctrl_c_is_left_to_the_server(monkeypatch: pytest.MonkeyPatch) -> None:
    before = signal.getsignal(signal.SIGINT)
    monkeypatch.setattr(sys, "stdin", SimpleNamespace(buffer=io.BytesIO()))
    try:
        extract_module.serve()
        assert signal.getsignal(signal.SIGINT) is signal.SIG_IGN
    finally:
        signal.signal(signal.SIGINT, before)
