"""Browsing tools, the cache resource, and the research prompt.

Post 17. Five tools, one resource, one prompt. The interesting one is
`screenshot_page`: a screenshot is an image, so it comes back as an **image
content block**, not as a dict of base64 serialised into a text block. A client
that receives the latter cannot show the user a picture, and the model gets a
long string of base64 instead of something it can look at.

Getting both an image block and a structured result takes one trick, and it is
worth knowing: annotate the return as `Annotated[CallToolResult, Meta]`. The
SDK reads the `CallToolResult` arm as "the handler owns the content blocks" and
the second arm as "derive the output schema from this". You hand back the
blocks you want and the structured metadata is still published and validated.
"""

from __future__ import annotations

import base64
import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import asdict, dataclass
from typing import Annotated

import anyio
from mcp.server.mcpserver.exceptions import ToolError
from mcp.server.mcpserver.prompts.base import Message, UserMessage
from mcp_types import CallToolResult, ImageContent, TextContent, ToolAnnotations

from .app import mcp
from .browser import browser
from .cache import CacheStats, cache
from .extract import Extraction
from .guard import require_web_address
from .worker import workers

# The default ceiling on how much text one `browse_url` call may return. Post 17
# spends its whole length on why the page had to shrink; handing back a 15,000
# word article would undo that.
DEFAULT_MAX_WORDS = 4_000
MAX_MAX_WORDS = 20_000

# Words alone are no limit: a text may have no spaces. An English word has about
# six characters with its space, so ten for each leave room for longer words.
CHARS_PER_WORD = 10

# The ceiling for `search_in_page`, in characters: a cap on words lets a text
# through that is written without spaces.
MAX_MATCH_CHARS = 20_000

# The longest that one page may take, from the wait for a place to the extracted
# text. Playwright's own limit ends with the navigation, and a script that never
# ends begins after it.
PAGE_SECONDS = 45

# How many pages may be open at once. Each one is a tab, and a tab needs memory.
MAX_OPEN_PAGES = 4
places = anyio.Semaphore(MAX_OPEN_PAGES)

# What a page decides itself also needs a limit: its address after redirects, and
# its picture. A picture of the window alone stays below the second one.
MAX_URL_CHARS = 4_000
MAX_PNG_BYTES = 5_000_000
MAX_ERROR_CHARS = 1_000

READ_ONLY = ToolAnnotations(
    read_only_hint=True,
    destructive_hint=False,
    idempotent_hint=True,
    open_world_hint=True,
)

# Clearing the cache is not read-only and not reversible, so it says so. The
# annotation is a hint for the host, not enforcement -- nothing stops a badly
# written tool from lying. The enforcement is that these functions genuinely do
# what they claim.
CACHE_WRITE = ToolAnnotations(
    read_only_hint=False,
    destructive_hint=True,
    idempotent_hint=True,
    open_world_hint=False,
)


@dataclass
class PageContent:
    """One browsed page: the clean text plus what it cost to get there."""

    url: str
    title: str
    text: str
    method: str
    raw_bytes: int
    clean_bytes: int
    reduction_percent: float
    word_count: int
    returned_words: int
    truncated: bool
    from_cache: bool


@dataclass
class ScreenshotMeta:
    """Structured metadata for a screenshot. The pixels ride in an image block."""

    url: str
    width: int
    height: int
    status: int | None
    png_bytes: int
    full_page: bool


@dataclass
class SearchMatch:
    """One paragraph that matched the query."""

    paragraph_index: int
    text: str


@dataclass
class SearchResult:
    """The result of searching within one page."""

    url: str
    title: str
    query: str
    total_matches: int
    returned: int
    truncated: bool
    matches: list[SearchMatch]
    word_count: int
    from_cache: bool


@dataclass
class CacheCleared:
    """What `clear_cache` removed."""

    entries_removed: int


@asynccontextmanager
async def page_limit() -> AsyncIterator[None]:
    """Wait for a free place and for the work on one page, but not for ever."""
    with anyio.move_on_after(PAGE_SECONDS) as limit:
        async with places:
            yield
    if limit.cancelled_caught:
        raise RuntimeError(f"not finished after {PAGE_SECONDS} seconds")


def check_address(url: str) -> None:
    """Refuse a final address that is a text of its own."""
    if len(url) > MAX_URL_CHARS:
        raise ValueError(f"the page has an address of {len(url)} characters")


async def load_page(url: str, *, use_cache: bool = True) -> tuple[Extraction, bool]:
    """Fetch, extract, cache. The pipeline every browsing tool runs.

    Returns the extraction and whether it came from the cache.
    """
    if use_cache:
        cached = cache.get(url)
        if cached is not None:
            return cached, True

    try:
        require_web_address(url)
        async with page_limit():
            page = await browser.require().fetch(url)
            check_address(page.url)
            # A website that answers "404, not found" has loaded perfectly well.
            # Its error page must not pass for the article.
            if page.status is not None and page.status >= 400:
                raise RuntimeError(f"{page.url} answered with HTTP status {page.status}")
            extraction = await workers.run(page.html, url=page.url, title=page.title)
    except Exception as exc:
        # The SDK turns this into an error result the model can read and react
        # to, which beats a stack trace or a success-shaped result with an
        # error message hidden in a text field.
        raise ToolError(f"could not load {url}: {str(exc)[:MAX_ERROR_CHARS]}") from exc

    cache.put(url, extraction)
    return extraction, False


@mcp.tool(
    title="Browse a URL",
    annotations=READ_ONLY,
)
async def browse_url(
    url: str,
    use_cache: bool = True,
    max_words: int = DEFAULT_MAX_WORDS,
) -> PageContent:
    """Load a page in a headless browser and return the article text.

    Renders JavaScript, then strips navigation, ads, scripts, and styling. The
    result reports how many bytes went in and how many came out, so you can see
    what was discarded.

    Args:
        url: The page to browse.
        use_cache: Reuse a recently extracted copy if one is cached.
        max_words: Cap on returned words, and at ten times as many characters.
            Clamped to a sane range.
    """
    max_words = max(100, min(max_words, MAX_MAX_WORDS))
    extraction, from_cache = await load_page(url, use_cache=use_cache)

    words = extraction.text.split()
    text = " ".join(words[:max_words]) if len(words) > max_words else extraction.text
    text = text[: max_words * CHARS_PER_WORD]
    truncated = len(text) < len(extraction.text)

    return PageContent(
        url=extraction.url or url,
        title=extraction.title,
        text=text,
        method=extraction.method,
        raw_bytes=extraction.raw_bytes,
        clean_bytes=extraction.clean_bytes,
        reduction_percent=extraction.reduction_percent,
        word_count=extraction.word_count,
        returned_words=len(text.split()),
        truncated=truncated,
        from_cache=from_cache,
    )


@mcp.tool(
    title="Screenshot a page",
    annotations=READ_ONLY,
)
async def screenshot_page(
    url: str,
    full_page: bool = False,
) -> Annotated[CallToolResult, ScreenshotMeta]:
    """Capture a page as a PNG image.

    Use this to see layout, verify that a page rendered, or read something that
    only exists as pixels. The image comes back as an image content block, so a
    host can display it inline.

    Args:
        url: The page to capture.
        full_page: Capture the whole scrollable page instead of the viewport.
    """
    try:
        require_web_address(url)
        async with page_limit():
            shot = await browser.require().screenshot(url, full_page=full_page)
        check_address(shot.url)
        if len(shot.png) > MAX_PNG_BYTES:
            raise ValueError(
                f"the picture has {len(shot.png)} bytes, and the limit is "
                f"{MAX_PNG_BYTES}. Try again with full_page=false."
            )
    except Exception as exc:
        raise ToolError(
            f"could not screenshot {url}: {str(exc)[:MAX_ERROR_CHARS]}"
        ) from exc

    meta = ScreenshotMeta(
        url=shot.url,
        width=shot.width,
        height=shot.height,
        status=shot.status,
        png_bytes=len(shot.png),
        full_page=full_page,
    )

    return CallToolResult(
        content=[
            TextContent(
                type="text",
                text=f"Screenshot of {shot.url} at {shot.width}x{shot.height}.",
            ),
            ImageContent(
                type="image",
                data=base64.b64encode(shot.png).decode("ascii"),
                mime_type="image/png",
            ),
        ],
        structured_content=asdict(meta),
    )


@mcp.tool(
    title="Search within a page",
    annotations=READ_ONLY,
)
async def search_in_page(
    url: str,
    query: str,
    max_matches: int = 10,
) -> SearchResult:
    """Find paragraphs on a page that mention a phrase.

    Cheaper than reading the whole page when you already know what you are
    looking for. Uses the cached extraction when one is available. `truncated`
    says that matches were left out or cut.

    Args:
        url: The page to search.
        query: Text to look for, case-insensitively.
        max_matches: How many matching paragraphs to return, at most.
    """
    max_matches = max(1, min(max_matches, 50))
    extraction, from_cache = await load_page(url)

    needle = query.strip().lower()
    # trafilatura puts each paragraph on a line of its own. markdownify keeps
    # line breaks inside a paragraph and leaves an empty line between two.
    separator = "\n" if extraction.method == "trafilatura" else "\n\n"
    paragraphs = [p.strip() for p in extraction.text.split(separator) if p.strip()]
    found = [
        SearchMatch(paragraph_index=index, text=paragraph)
        for index, paragraph in enumerate(paragraphs)
        if needle and needle in paragraph.lower()
    ]

    matches: list[SearchMatch] = []
    room = MAX_MATCH_CHARS
    truncated = len(found) > max_matches
    for match in found[:max_matches]:
        if len(match.text) > room:
            truncated = True
            if room < len(needle):
                break
            # Cut around the phrase, so that a match always shows it.
            before = (room - len(needle)) // 2
            start = max(0, match.text.lower().find(needle) - before)
            match.text = match.text[start : start + room]
        matches.append(match)
        room -= len(match.text)

    return SearchResult(
        url=extraction.url or url,
        title=extraction.title,
        query=query,
        total_matches=len(found),
        returned=len(matches),
        truncated=truncated,
        matches=matches,
        word_count=extraction.word_count,
        from_cache=from_cache,
    )


@mcp.tool(
    title="Get cache statistics",
    annotations=READ_ONLY,
)
def get_cache_stats() -> CacheStats:
    """Report how many pages are cached, how many are stale, and the hit rate."""
    return cache.stats()


@mcp.tool(
    title="Clear the page cache",
    annotations=CACHE_WRITE,
)
def clear_cache() -> CacheCleared:
    """Drop every cached page so the next browse fetches fresh content."""
    return CacheCleared(entries_removed=cache.clear())


@mcp.resource(
    "browser://cache-stats",
    title="Page cache statistics",
    mime_type="application/json",
)
def cache_stats_resource() -> str:
    """The same numbers as `get_cache_stats`, for a user to pin into context.

    A tool is called by the model when it decides it needs something. A resource
    is read by the application, usually because a user attached it. The same
    data can legitimately be both.
    """
    return json.dumps(asdict(cache.stats()), indent=2)


@mcp.prompt(
    title="Research a topic",
    description="Start a multi-source research pass with citations.",
)
def research_topic(topic: str, sources: int = 3) -> list[Message]:
    """Build an opening message that sets the rules of the research pass."""
    sources = max(1, min(sources, 10))
    return [
        UserMessage(
            f"Research this topic: {topic}\n\n"
            f"Work through at least {sources} independent sources.\n\n"
            "How to use this server:\n"
            "- `research_urls(topic, urls)` visits several pages, summarizes "
            "each, and returns claims with the URL each one came from. Start "
            "here when you already have candidate links.\n"
            "- `browse_url(url)` returns one page's article text.\n"
            "- `search_in_page(url, query)` is cheaper than reading a whole "
            "page when you know the phrase you want.\n"
            "- `screenshot_page(url)` when the answer is visual.\n\n"
            "Rules for the write-up: every claim carries the URL it came from. "
            "If you cannot attribute a claim to a page you actually visited, "
            "leave it out and say what is missing."
        )
    ]
