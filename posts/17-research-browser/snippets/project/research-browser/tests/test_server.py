"""In-memory protocol tests.

`Client(mcp)` connects straight to the server object with no subprocess and no
socket, so these run in milliseconds and still go through the real protocol
machinery: schemas, validation, result shapes, and content-block types.

Note the shape of every test: the client is opened with `async with` inside the
test body, not handed over by a yield fixture. The client owns an anyio task
group, and a task group has to be exited by the same task that entered it. A
yield fixture tears down in a different task and you get "Attempted to exit
cancel scope in a different task" on every test.
"""

from __future__ import annotations

import asyncio
import base64
import pathlib

import pytest
from mcp import Client

from conftest import (
    ARTICLE_URL,
    MISSING_URL,
    PORTAL_URL,
    SPA_URL,
    FixtureFetcher,
    blank_png,
)
from research_browser import mcp, research, tools
from research_browser.browser import PageResult, ScreenshotResult, browser
from research_browser.cache import cache
from research_browser.research import (
    Budget,
    CitationLog,
    MissingSourceError,
    run_research,
)
from research_browser.summarize import (
    ExtractiveSummarizer,
    split_sentences,
    use_summarizer,
)

SRC = pathlib.Path(__file__).resolve().parents[1] / "src"

# Emoji, dingbats, pictographs, and arrows. The first edition of this server
# returned strings full of them; a model gains nothing from them and a terminal
# host renders half of them as boxes. Codepoint ranges rather than literals, so
# that this file stays readable in an editor that does not have the fonts.
EMOJI_RANGES = (
    (0x2190, 0x21FF),  # arrows
    (0x2300, 0x23FF),  # miscellaneous technical
    (0x2460, 0x24FF),  # enclosed alphanumerics
    (0x25A0, 0x27BF),  # geometric shapes, miscellaneous symbols, dingbats
    (0x2B00, 0x2BFF),  # miscellaneous symbols and arrows
    (0xFE0F, 0xFE0F),  # variation selector 16
    (0x1F000, 0x1FAFF),  # the emoji planes
)


def find_emoji(text: str) -> str | None:
    """Return the first emoji-ish character in `text`, or None."""
    for character in text:
        code = ord(character)
        if any(low <= code <= high for low, high in EMOJI_RANGES):
            return character
    return None


# --------------------------------------------------------------------------
# Discovery
# --------------------------------------------------------------------------


async def test_every_tool_publishes_an_output_schema() -> None:
    """A missing output schema is a silent failure, so assert on it.

    `screenshot_page` is the interesting case: it returns a hand-built
    CallToolResult so it can emit an image block, and still publishes a schema
    because its return is annotated `Annotated[CallToolResult, ScreenshotMeta]`.
    """
    async with Client(mcp) as c:
        tools = (await c.list_tools()).tools
        assert tools, "server registered no tools"
        for tool in tools:
            assert tool.output_schema is not None, f"{tool.name} has no output schema"


async def test_every_tool_declares_annotations() -> None:
    async with Client(mcp) as c:
        for tool in (await c.list_tools()).tools:
            assert tool.annotations is not None, f"{tool.name} has no annotations"
            assert tool.annotations.read_only_hint is not None, tool.name


async def test_the_only_non_read_only_tool_is_the_one_that_clears_the_cache() -> None:
    async with Client(mcp) as c:
        tools = {t.name: t for t in (await c.list_tools()).tools}

    writers = [n for n, t in tools.items() if t.annotations.read_only_hint is False]
    assert writers == ["clear_cache"]
    assert tools["clear_cache"].annotations.destructive_hint is True


async def test_the_expected_surface_is_registered() -> None:
    async with Client(mcp) as c:
        tools = {t.name for t in (await c.list_tools()).tools}
        resources = {str(r.uri) for r in (await c.list_resources()).resources}
        prompts = {p.name for p in (await c.list_prompts()).prompts}

    assert tools == {
        "browse_url",
        "screenshot_page",
        "search_in_page",
        "get_cache_stats",
        "clear_cache",
        "summarize_page",
        "research_urls",
    }
    assert "browser://cache-stats" in resources
    assert "research_topic" in prompts


# --------------------------------------------------------------------------
# Post 17: browsing and the size reduction
# --------------------------------------------------------------------------


async def test_browse_url_returns_the_article_and_the_receipt() -> None:
    async with Client(mcp) as c:
        result = await c.call_tool("browse_url", {"url": ARTICLE_URL})

    assert result.result_type == "complete"
    data = result.structured_content
    assert data["method"] == "trafilatura"
    assert data["raw_bytes"] > 70_000
    assert data["clean_bytes"] < 6_000
    assert data["reduction_percent"] > 90
    assert "Where the bytes actually go" in data["text"]
    assert data["from_cache"] is False


async def test_browse_url_caps_what_it_returns_and_says_so() -> None:
    async with Client(mcp) as c:
        result = await c.call_tool(
            "browse_url", {"url": ARTICLE_URL, "max_words": 100}
        )

    data = result.structured_content
    assert data["truncated"] is True
    assert data["returned_words"] <= 100
    assert data["word_count"] > 100


@pytest.mark.parametrize("word", ["会場は一九一一年に建てられました。", "Title"])
async def test_the_limit_of_browse_url_holds_without_spaces(word: str) -> None:
    browser.use(OnePage(f"<html><body><article><p>{word * 5_000}</p></article></body></html>"))
    async with Client(mcp) as c:
        result = await c.call_tool("browse_url", {"url": ARTICLE_URL, "max_words": 100})

    data = result.structured_content
    assert len(data["text"]) == 100 * tools.CHARS_PER_WORD
    assert data["truncated"] is True


async def test_the_second_browse_of_a_url_is_served_from_the_cache() -> None:
    async with Client(mcp) as c:
        first = await c.call_tool("browse_url", {"url": ARTICLE_URL})
        second = await c.call_tool("browse_url", {"url": ARTICLE_URL})

        assert first.structured_content["from_cache"] is False
        assert second.structured_content["from_cache"] is True
        # One navigation, two calls.
        assert browser.require().fetched == [ARTICLE_URL]


async def test_use_cache_false_forces_a_fresh_fetch() -> None:
    async with Client(mcp) as c:
        await c.call_tool("browse_url", {"url": ARTICLE_URL})
        result = await c.call_tool(
            "browse_url", {"url": ARTICLE_URL, "use_cache": False}
        )

        assert result.structured_content["from_cache"] is False
        assert browser.require().fetched == [ARTICLE_URL, ARTICLE_URL]


async def test_a_page_that_will_not_load_is_an_error_not_a_success() -> None:
    async with Client(mcp) as c:
        result = await c.call_tool("browse_url", {"url": MISSING_URL})

    assert result.is_error is True
    assert "could not load" in result.content[0].text


class OnePage(FixtureFetcher):
    """Answers every address with the same page, status, and final address."""

    def __init__(self, html: str, *, status: int = 200, lands_on: str = "") -> None:
        super().__init__()
        self.html, self.status, self.lands_on = html, status, lands_on

    async def fetch(self, url: str, **_: object) -> PageResult:
        self.fetched.append(url)
        return PageResult(self.lands_on or url, "Title", self.html, self.status)


@pytest.mark.parametrize("tool", ["browse_url", "screenshot_page", "search_in_page"])
@pytest.mark.parametrize(
    "url", ["file:///C:/notes.txt", "data:text/html,hello", "chrome://version", "notes"]
)
async def test_only_web_addresses_reach_the_browser(tool: str, url: str) -> None:
    arguments = {"url": url} | ({"query": "a"} if tool == "search_in_page" else {})
    async with Client(mcp) as c:
        result = await c.call_tool(tool, arguments)

    assert result.is_error is True
    assert "only http and https" in result.content[0].text
    assert browser.require().fetched == browser.require().screenshotted == []


async def test_an_error_page_is_an_error_and_is_not_cached(article_html: str) -> None:
    browser.use(OnePage(article_html, status=404))
    async with Client(mcp) as c:
        result = await c.call_tool("browse_url", {"url": ARTICLE_URL})

    assert result.is_error is True
    assert "HTTP status 404" in result.content[0].text
    assert cache.stats().entries == 0


async def test_the_result_names_the_address_where_the_browser_ended_up(
    article_html: str,
) -> None:
    browser.use(OnePage(article_html, lands_on="https://example.com/moved"))
    async with Client(mcp) as c:
        result = await c.call_tool("browse_url", {"url": ARTICLE_URL})

    assert result.structured_content["url"] == "https://example.com/moved"


@pytest.mark.parametrize("tool", ["browse_url", "screenshot_page"])
async def test_a_page_that_never_finishes_is_given_up(
    tool: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    class Endless(FixtureFetcher):
        async def fetch(self, url: str, **_: object) -> PageResult:
            await asyncio.sleep(3600)

        async def screenshot(self, url: str, **_: object):
            await asyncio.sleep(3600)

    monkeypatch.setattr(tools, "PAGE_SECONDS", 0.05)
    browser.use(Endless())
    async with Client(mcp) as c:
        result = await asyncio.wait_for(c.call_tool(tool, {"url": ARTICLE_URL}), 10)

    assert result.is_error is True
    assert "not finished after" in result.content[0].text


@pytest.mark.parametrize("tool", ["browse_url", "screenshot_page"])
async def test_a_final_address_has_a_limit(tool: str) -> None:
    long = "https://example.com/?" + "x" * 100_000

    class Redirected(FixtureFetcher):
        async def fetch(self, url: str, **_: object) -> PageResult:
            return PageResult(long, "Title", "<p>text</p>", 200)

        async def screenshot(self, url: str, **_: object) -> ScreenshotResult:
            return ScreenshotResult(long, blank_png(10, 10), 200)

    browser.use(Redirected())
    async with Client(mcp) as c:
        result = await c.call_tool(tool, {"url": ARTICLE_URL})

    assert result.is_error is True
    assert "an address of 100021 characters" in result.content[0].text


@pytest.mark.parametrize("tool", ["browse_url", "screenshot_page"])
async def test_an_error_message_has_a_limit(tool: str) -> None:
    class Talkative(FixtureFetcher):
        async def fetch(self, url: str, **_: object) -> PageResult:
            raise RuntimeError("x" * 100_000)

        screenshot = fetch

    browser.use(Talkative())
    async with Client(mcp) as c:
        result = await c.call_tool(tool, {"url": ARTICLE_URL})

    assert result.is_error is True
    assert len(result.content[0].text) < 1_200


async def test_only_a_few_pages_are_open_at_once() -> None:
    class Counting(FixtureFetcher):
        now = most = 0

        async def fetch(self, url: str, **_: object) -> PageResult:
            self.now += 1
            self.most = max(self.most, self.now)
            await asyncio.sleep(0.02)
            self.now -= 1
            return PageResult(url, "Title", "<p>text</p>", 200)

    counting = Counting()
    browser.use(counting)
    async with Client(mcp) as c:
        results = await asyncio.gather(
            *(c.call_tool("browse_url", {"url": f"{ARTICLE_URL}?{n}"}) for n in range(12))
        )

    assert not any(result.is_error for result in results)
    assert counting.most == tools.MAX_OPEN_PAGES


async def test_a_javascript_page_is_worth_a_browser() -> None:
    """The same URL, fetched two ways, through the real tool.

    With rendering off the fetcher behaves like `requests.get`: it returns the
    shell the server sent. With rendering on it returns what a reader sees. The
    gap between the two word counts is the argument for Playwright.
    """
    browser.use(FixtureFetcher(render=False))
    async with Client(mcp) as c:
        fetched = (await c.call_tool("browse_url", {"url": SPA_URL})).structured_content

    browser.use(FixtureFetcher(render=True))
    async with Client(mcp) as c:
        rendered = (
            await c.call_tool("browse_url", {"url": SPA_URL})
        ).structured_content

    assert fetched["raw_bytes"] > 40_000
    assert fetched["word_count"] < 15
    assert rendered["word_count"] > 200
    assert "Every page in this study" in rendered["text"]


async def test_search_in_page_returns_only_matching_paragraphs() -> None:
    async with Client(mcp) as c:
        result = await c.call_tool(
            "search_in_page", {"url": ARTICLE_URL, "query": "extractor"}
        )

    data = result.structured_content
    assert data["total_matches"] >= 1
    for match in data["matches"]:
        assert "extractor" in match["text"].lower()
    # "Contains the word" is true of the whole article as well. Its size is not.
    returned = sum(len(match["text"].split()) for match in data["matches"])
    assert returned < data["word_count"] / 2
    assert data["truncated"] is False


async def test_search_in_page_has_a_limit_that_spaces_do_not_matter_to() -> None:
    html = (
        "<html><body><article>"
        + "".join(f"<p>{'会場は一九一一年に建てられました。' * 40}{n}</p>" for n in range(200))
        + "</article></body></html>"
    )
    browser.use(OnePage(html))
    async with Client(mcp) as c:
        result = await c.call_tool(
            "search_in_page", {"url": ARTICLE_URL, "query": "会場", "max_matches": 50}
        )

    data = result.structured_content
    assert sum(len(match["text"]) for match in data["matches"]) <= tools.MAX_MATCH_CHARS
    assert data["truncated"] is True
    assert data["returned"] == len(data["matches"]) < data["total_matches"]


async def test_a_match_that_is_cut_still_shows_the_phrase() -> None:
    filler = "会場は一九一一年に建てられました。" * 1500
    browser.use(OnePage(f"<html><body><article><p>{filler}楽屋{filler}</p></article></body></html>"))
    async with Client(mcp) as c:
        result = await c.call_tool("search_in_page", {"url": ARTICLE_URL, "query": "楽屋"})

    data = result.structured_content
    assert data["truncated"] is True
    assert [len(match["text"]) for match in data["matches"]] == [tools.MAX_MATCH_CHARS]
    assert "楽屋" in data["matches"][0]["text"]


async def test_search_in_page_keeps_a_wrapped_paragraph_together() -> None:
    """The fallback extractor keeps line breaks that the HTML had inside a paragraph."""
    browser.use(OnePage("<html><body><p>First line,\nsecond line.</p><p>Other.</p></body></html>"))
    async with Client(mcp) as c:
        result = await c.call_tool(
            "search_in_page", {"url": ARTICLE_URL, "query": "second"}
        )

    assert [m["text"] for m in result.structured_content["matches"]] == [
        "First line,\nsecond line."
    ]


async def test_search_in_page_reports_a_clean_miss() -> None:
    async with Client(mcp) as c:
        result = await c.call_tool(
            "search_in_page", {"url": ARTICLE_URL, "query": "kubernetes"}
        )

    data = result.structured_content
    assert data["total_matches"] == 0
    assert data["matches"] == []
    assert data["word_count"] > 0


# --------------------------------------------------------------------------
# Post 17: screenshots come back as images
# --------------------------------------------------------------------------


async def test_screenshot_returns_a_real_image_content_block() -> None:
    """The defect this replaces returned a list of dicts.

    The SDK serialised that to JSON inside a text block, so the host had a few
    kilobytes of base64 prose and no picture. An image needs an image block.
    """
    async with Client(mcp) as c:
        result = await c.call_tool("screenshot_page", {"url": ARTICLE_URL})

    kinds = [block.type for block in result.content]
    assert kinds == ["text", "image"]

    image = result.content[1]
    assert image.mime_type == "image/png"
    # Decodes, and decodes to an actual PNG.
    assert base64.b64decode(image.data).startswith(b"\x89PNG\r\n\x1a\n")

    # No base64 leaked into the text block.
    assert "base64" not in result.content[0].text
    assert image.data not in result.content[0].text


async def test_screenshot_also_publishes_structured_metadata() -> None:
    async with Client(mcp) as c:
        result = await c.call_tool(
            "screenshot_page", {"url": ARTICLE_URL, "full_page": True}
        )

    data = result.structured_content
    assert data["url"] == ARTICLE_URL
    # The size is that of the picture, and not of the browser's window.
    assert (data["width"], data["height"]) == (1280, 4800)
    assert data["status"] == 200
    assert data["full_page"] is True
    assert data["png_bytes"] > 0
    # The pixels are not duplicated into the structured result.
    assert "data" not in data


async def test_a_picture_that_is_too_large_is_an_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(tools, "MAX_PNG_BYTES", 250)
    async with Client(mcp) as c:
        window = await c.call_tool("screenshot_page", {"url": ARTICLE_URL})
        page = await c.call_tool("screenshot_page", {"url": ARTICLE_URL, "full_page": True})

    assert window.is_error is not True
    assert page.is_error is True
    assert "full_page=false" in page.content[0].text


async def test_a_screenshot_that_fails_is_an_error() -> None:
    async with Client(mcp) as c:
        result = await c.call_tool("screenshot_page", {"url": MISSING_URL})

    assert result.is_error is True
    assert "could not screenshot" in result.content[0].text


# --------------------------------------------------------------------------
# Post 17: the cache tools, resource, and prompt
# --------------------------------------------------------------------------


async def test_cache_stats_reflect_real_activity() -> None:
    async with Client(mcp) as c:
        await c.call_tool("browse_url", {"url": ARTICLE_URL})
        await c.call_tool("browse_url", {"url": ARTICLE_URL})
        stats = (await c.call_tool("get_cache_stats", {})).structured_content

    assert stats["entries"] == 1
    assert stats["hits"] == 1
    assert stats["misses"] == 1
    assert stats["max_entries"] > 0


async def test_clear_cache_reports_what_it_removed() -> None:
    async with Client(mcp) as c:
        await c.call_tool("browse_url", {"url": ARTICLE_URL})
        cleared = (await c.call_tool("clear_cache", {})).structured_content
        stats = (await c.call_tool("get_cache_stats", {})).structured_content

    assert cleared["entries_removed"] == 1
    assert stats["entries"] == 0


async def test_the_cache_resource_serves_the_same_numbers() -> None:
    async with Client(mcp) as c:
        await c.call_tool("browse_url", {"url": ARTICLE_URL})
        result = await c.read_resource("browser://cache-stats")

    assert result.contents[0].mime_type == "application/json"
    assert '"entries": 1' in result.contents[0].text


async def test_the_research_prompt_names_the_topic_and_demands_citations() -> None:
    async with Client(mcp) as c:
        # Prompt arguments are strings on the wire; the SDK coerces them to the
        # handler's annotated types.
        result = await c.get_prompt(
            "research_topic", {"topic": "data portability", "sources": "4"}
        )

    text = result.messages[0].content.text
    assert "data portability" in text
    assert "at least 4" in text
    assert "every claim carries the URL it came from" in text


# --------------------------------------------------------------------------
# Post 18: summarizing one page
# --------------------------------------------------------------------------


async def test_summarize_page_names_the_summarizer_that_actually_ran() -> None:
    async with Client(mcp) as c:
        result = await c.call_tool(
            "summarize_page", {"url": ARTICLE_URL, "max_sentences": 3}
        )

    data = result.structured_content
    assert data["summarizer"] == "extractive"
    assert data["requested_summarizer"] == "extractive"
    assert data["fell_back"] is False
    assert data["note"] == ""
    assert data["summary_words"] < data["page_words"]
    assert data["reduction_percent"] > 50


async def test_summarize_page_returns_sentences_that_are_on_the_page() -> None:
    async with Client(mcp) as c:
        page = await c.call_tool("browse_url", {"url": ARTICLE_URL})
        summary = await c.call_tool("summarize_page", {"url": ARTICLE_URL})

    body = page.structured_content["text"]
    for sentence in split_sentences(summary.structured_content["summary"]):
        assert sentence in body


# --------------------------------------------------------------------------
# Post 18: multi-page research, citations, and budgets
# --------------------------------------------------------------------------


async def test_research_returns_a_citation_for_every_claim() -> None:
    async with Client(mcp) as c:
        result = await c.call_tool(
            "research_urls",
            {"topic": "page weight", "urls": [ARTICLE_URL, PORTAL_URL]},
        )

    report = result.structured_content
    assert report["pages_visited"] == 2
    assert report["citations"], "a research pass with no citations is not a report"

    visited = {source["url"] for source in report["sources"]}
    for citation in report["citations"]:
        assert citation["url"] in visited
        assert citation["claim"].strip()


async def test_extractive_claims_are_marked_verbatim() -> None:
    """An extractive claim is quotable; a paraphrase would not be."""
    async with Client(mcp) as c:
        result = await c.call_tool(
            "research_urls", {"topic": "page weight", "urls": [ARTICLE_URL]}
        )

    citations = result.structured_content["citations"]
    assert citations
    assert all(c["verbatim"] for c in citations)


async def test_research_reports_the_reduction_across_all_sources() -> None:
    async with Client(mcp) as c:
        result = await c.call_tool(
            "research_urls",
            {"topic": "page weight", "urls": [ARTICLE_URL, PORTAL_URL, SPA_URL]},
        )

    report = result.structured_content
    assert report["words_read"] > report["words_returned"]
    assert report["reduction_percent"] > 50
    for source in report["sources"]:
        assert source["raw_bytes"] > source["clean_bytes"]
        assert source["summarizer"] == "extractive"
        assert source["fell_back"] is False


async def test_the_page_budget_stops_the_loop_and_says_so() -> None:
    async with Client(mcp) as c:
        result = await c.call_tool(
            "research_urls",
            {
                "topic": "page weight",
                "urls": [ARTICLE_URL, PORTAL_URL, SPA_URL],
                "max_pages": 2,
            },
        )

    report = result.structured_content
    assert report["pages_visited"] == 2
    assert "page limit reached" in report["stopped_because"]


async def test_the_word_budget_stops_the_loop_and_says_so() -> None:
    async with Client(mcp) as c:
        result = await c.call_tool(
            "research_urls",
            {
                "topic": "page weight",
                "urls": [ARTICLE_URL, PORTAL_URL, SPA_URL],
                "max_words": 500,
            },
        )

    report = result.structured_content
    assert report["pages_visited"] < 3
    assert "word limit reached" in report["stopped_because"]


async def test_a_dead_link_is_recorded_rather_than_ending_the_pass() -> None:
    async with Client(mcp) as c:
        result = await c.call_tool(
            "research_urls",
            {"topic": "page weight", "urls": [MISSING_URL, ARTICLE_URL]},
        )

    report = result.structured_content
    assert report["pages_visited"] == 1
    assert report["pages_failed"] == 1
    assert any(MISSING_URL in failure for failure in report["failures"])
    assert report["stopped_because"] == "completed: attempted every source"


class Provider:
    """Plays a paid summariser: fails for some pages, and keeps what it was given."""

    name = "anthropic:stub"

    def __init__(self, reply: str = "In its own words.", fails_for: str | None = None) -> None:
        self.reply, self.fails_for = reply, fails_for
        self.texts: list[str] = []

    async def summarize(self, text: str, **_: object) -> str:
        self.texts.append(text)
        if self.fails_for is not None and self.fails_for in text:
            raise RuntimeError("401 invalid x-api-key")
        return self.reply


async def call_research(**arguments: object) -> dict:
    async with Client(mcp) as c:
        result = await c.call_tool("research_urls", {"topic": "page weight", **arguments})
    assert result.is_error is False
    return result.structured_content


async def test_the_report_names_the_model_only_if_it_wrote_every_summary() -> None:
    use_summarizer(Provider())
    report = await call_research(urls=[ARTICLE_URL, PORTAL_URL])

    assert report["summarizer"] == report["requested_summarizer"] == "anthropic:stub"
    assert report["pages_fell_back"] == 0
    assert [source["note"] for source in report["sources"]] == ["", ""]


async def test_a_report_of_fallbacks_does_not_name_the_model() -> None:
    use_summarizer(Provider(fails_for=""))
    report = await call_research(urls=[ARTICLE_URL, PORTAL_URL])

    assert report["summarizer"] == "extractive"
    assert report["requested_summarizer"] == "anthropic:stub"
    assert report["pages_fell_back"] == 2
    assert all("401 invalid x-api-key" in source["note"] for source in report["sources"])


async def test_a_report_with_two_summarizers_says_mixed() -> None:
    use_summarizer(Provider(fails_for="consultation"))
    report = await call_research(urls=[ARTICLE_URL, PORTAL_URL])

    assert report["summarizer"] == "mixed"
    assert report["pages_fell_back"] == 1
    assert [s["summarizer"] for s in report["sources"]] == ["anthropic:stub", "extractive"]


@pytest.mark.parametrize("urls", [[], [MISSING_URL]])
async def test_a_report_without_a_page_names_no_summarizer(urls: list[str]) -> None:
    report = await call_research(urls=urls)

    assert report["summarizer"] == "none"
    assert report["requested_summarizer"] == "extractive"


async def test_dead_links_run_into_the_attempt_limit() -> None:
    dead = [f"https://example.com/invented/{n}" for n in range(200)]
    report = await call_research(urls=[*dead, ARTICLE_URL], max_pages=3)

    assert browser.require().fetched == dead[:6]
    assert report["pages_failed"] == 6
    assert report["stopped_because"] == (
        "budget: attempt limit reached (6), 195 source(s) not visited"
    )


async def test_dead_links_to_the_end_of_the_list_are_not_a_limit() -> None:
    report = await call_research(urls=[f"https://example.com/{n}" for n in range(6)], max_pages=3)

    assert report["stopped_because"] == "stopped: no source could be read"


async def test_one_long_page_cannot_go_over_the_word_budget() -> None:
    provider = Provider("word word. The last sentence has eleven words and it stands here.")
    use_summarizer(provider)
    body = "word " * 65_000 + "word. The last sentence has eleven words and it stands here."
    browser.use(OnePage(f"<html><body><article><p>{body}</p></article></body></html>"))

    report = await call_research(urls=[ARTICLE_URL, PORTAL_URL], max_words=600)

    assert [len(text.split()) for text in provider.texts] == [600]
    assert report["words_read"] == 600
    assert report["sources"][0]["truncated"] is True
    assert report["sources"][0]["word_count"] > 65_000
    assert "word limit reached (600)" in report["stopped_because"]
    # The flag looks at the whole page, not only at the part that was read.
    assert report["citations"][-1]["claim"].startswith("The last sentence")
    assert report["citations"][-1]["verbatim"] is True


async def test_the_second_page_gets_what_the_first_one_left() -> None:
    provider = Provider()
    use_summarizer(provider)
    report = await call_research(urls=[ARTICLE_URL, PORTAL_URL], max_words=750)

    assert [len(text.split()) for text in provider.texts] == [707, 43]
    assert report["words_read"] == 750
    assert [source["truncated"] for source in report["sources"]] == [False, True]
    assert report["stopped_because"] == "completed: attempted every source"


@pytest.mark.parametrize("tool", ["research_urls", "summarize_page"])
async def test_a_page_without_spaces_is_cut_too(tool: str) -> None:
    provider = Provider()
    use_summarizer(provider)
    browser.use(OnePage(f"<html><body><article><p>{'会場は一九一一年に建てられました。' * 5000}</p></article></body></html>"))
    arguments = {"urls": [ARTICLE_URL], "topic": "a"} if tool == "research_urls" else {"url": ARTICLE_URL}
    async with Client(mcp) as c:
        data = (await c.call_tool(tool, arguments)).structured_content

    assert len(provider.texts[0]) <= 40_000 + len("[...]")
    assert (data["sources"][0] if tool == "research_urls" else data)["truncated"] is True


async def test_page_words_counts_the_whole_page_even_if_it_was_cut() -> None:
    provider = Provider()
    use_summarizer(provider)
    browser.use(OnePage(f"<html><body><article><p>{'word ' * 15_000}</p></article></body></html>"))
    async with Client(mcp) as c:
        data = (await c.call_tool("summarize_page", {"url": ARTICLE_URL})).structured_content

    assert len(provider.texts[0].split()) == 8_000
    assert data["page_words"] == 15_000
    assert data["truncated"] is True


async def test_a_page_that_fits_is_handed_over_as_it_is() -> None:
    provider = Provider()
    use_summarizer(provider)
    async with Client(mcp) as c:
        page = (await c.call_tool("browse_url", {"url": ARTICLE_URL})).structured_content
        data = (await c.call_tool("summarize_page", {"url": ARTICLE_URL})).structured_content

    assert provider.texts == [page["text"]]
    assert data["truncated"] is False


async def test_a_sentence_that_our_own_cut_went_through_is_not_verbatim() -> None:
    text = "It is known. The harbour will close only if the council votes for it."
    short, truncated = research.cut(text, 7)

    assert truncated is True
    assert short == "It is known. The harbour will close[...]"
    claim = split_sentences(short)[-1]
    log = CitationLog()
    assert log.add(claim, url=ARTICLE_URL, title="A", source_text=text).verbatim is False


@pytest.mark.parametrize(("asked", "allowed"), [(10**9, 80_000), (100, 500), (900, 900)])
async def test_the_tool_keeps_max_words_between_two_limits(
    asked: int, allowed: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    budgets: list[Budget] = []

    async def spy(*args: object, budget: Budget, **kwargs: object):
        budgets.append(budget)
        return await run_research(*args, budget=budget, **kwargs)

    monkeypatch.setattr(research, "run_research", spy)
    await call_research(urls=[ARTICLE_URL], max_words=asked)

    assert budgets[0].max_words == allowed


async def test_duplicate_urls_do_not_spend_the_budget_twice() -> None:
    async with Client(mcp) as c:
        result = await c.call_tool(
            "research_urls",
            {"topic": "page weight", "urls": [ARTICLE_URL, ARTICLE_URL, ARTICLE_URL]},
        )

    assert result.structured_content["pages_visited"] == 1


async def test_research_with_no_sources_says_so_instead_of_inventing_any() -> None:
    async with Client(mcp) as c:
        result = await c.call_tool(
            "research_urls", {"topic": "page weight", "urls": []}
        )

    report = result.structured_content
    assert report["citations"] == []
    assert report["sources"] == []
    assert "no sources" in report["stopped_because"]


# --------------------------------------------------------------------------
# Post 18: provenance is enforced, not requested
# --------------------------------------------------------------------------


def test_a_claim_with_no_source_cannot_be_recorded() -> None:
    log = CitationLog()

    with pytest.raises(MissingSourceError):
        log.add("Page weight is mostly boilerplate.", url="", title="Somewhere")
    with pytest.raises(MissingSourceError):
        log.add("Page weight is mostly boilerplate.", url="   ", title="Somewhere")

    assert log.entries == []


def test_an_empty_claim_cannot_be_recorded() -> None:
    log = CitationLog()

    with pytest.raises(MissingSourceError):
        log.add("   ", url="https://example.com/a", title="A")

    assert log.entries == []


def test_a_claim_that_is_not_in_the_source_is_not_marked_verbatim() -> None:
    log = CitationLog()

    citation = log.add(
        "A paraphrase a model might produce.",
        url="https://example.com/a",
        title="A",
        source_text="The page said something else entirely.",
    )

    assert citation.verbatim is False


async def test_the_report_carries_no_claim_without_a_url() -> None:
    report = await run_research(
        "page weight",
        [ARTICLE_URL, PORTAL_URL],
        summarizer=ExtractiveSummarizer(),
        budget=Budget(max_pages=2),
    )

    assert report.citations
    assert all(c.url for c in report.citations)


# --------------------------------------------------------------------------
# Post 17 defect: no emoji anywhere
# --------------------------------------------------------------------------


def test_no_emoji_in_any_source_file() -> None:
    """Cheapest possible regression test for the tidiest possible defect."""
    offenders: list[str] = []
    for path in sorted(SRC.rglob("*.py")):
        for number, line in enumerate(
            path.read_text(encoding="utf-8").splitlines(), start=1
        ):
            found = find_emoji(line)
            if found is not None:
                offenders.append(f"{path.name}:{number}: U+{ord(found):04X}")
    assert offenders == []


async def test_no_emoji_in_anything_a_tool_returns() -> None:
    async with Client(mcp) as c:
        results = [
            await c.call_tool("browse_url", {"url": ARTICLE_URL}),
            await c.call_tool("screenshot_page", {"url": ARTICLE_URL}),
            await c.call_tool(
                "search_in_page", {"url": ARTICLE_URL, "query": "bytes"}
            ),
            await c.call_tool("summarize_page", {"url": PORTAL_URL}),
            await c.call_tool(
                "research_urls",
                {"topic": "page weight", "urls": [ARTICLE_URL, MISSING_URL]},
            ),
            await c.call_tool("get_cache_stats", {}),
            await c.call_tool("clear_cache", {}),
        ]
        prompt = await c.get_prompt("research_topic", {"topic": "page weight"})
        resource = await c.read_resource("browser://cache-stats")

    texts: list[str] = [prompt.messages[0].content.text, resource.contents[0].text]
    for result in results:
        for block in result.content:
            if block.type == "text":
                texts.append(block.text)

    for text in texts:
        found = find_emoji(text)
        assert found is None, f"U+{ord(found):04X} in {text[:80]!r}"
