"""Content extraction, and the number that justifies the whole server.

Post 17. Fetching the page is the easy part. The value lies in throwing away
navigation, cookie banners, and inline CSS, which would otherwise fill the
model's context: more than ninety percent of the bytes on the test pages.

So every extraction reports what it cost and what it saved: bytes in, bytes
out, and the ratio between them. Those are the numbers post 17 quotes, and the
test suite asserts them against the committed fixtures so they stay honest.

Two extractors, in order:

- `trafilatura` is built for articles. It finds the main text node and drops
  everything around it.
- `markdownify` is the fallback for pages trafilatura declines: documentation,
  forums, search results, anything that is not shaped like an article. It keeps
  more boilerplate, which is exactly why it is second.

When both come back empty the method is reported as `empty` rather than dressed
up as a successful extraction. A JavaScript shell fetched without a browser is
not that case: the fallback keeps its title, so read the word count beside the
method.

The server runs this file as a script in processes of its own: see `serve` below
and `worker.py`. So it imports nothing from the package.
"""

from __future__ import annotations

import faulthandler
import json
import logging
import re
import signal
import sys
from dataclasses import asdict, dataclass

import trafilatura
from bs4 import BeautifulSoup
from markdownify import markdownify

log = logging.getLogger("research-browser.extract")

# Below this, an "extraction" is a nav bar and a copyright line. Treat it as a
# miss and let the next extractor try.
MIN_USEFUL_CHARS = 200

# Elements the fallback removes outright, contents included.
#
# This has to happen before markdownify sees the document. markdownify's own
# `strip=` argument removes the *tag* and keeps the *text*, which on a `<script>`
# means the page's JavaScript comes back as prose. On tests/fixtures/spa-shell.html
# that turned a JavaScript shell into 2,539 words, 1,777 of them from <script>
# elements (1,433 of those the serialised page store), extracted with every
# appearance of success.
_DROP_ELEMENTS = (
    "script",
    "style",
    "noscript",
    "template",
    "svg",
    "iframe",
    "form",
    "nav",
    "header",
    "footer",
    "aside",
)

_BLANK_RUN = re.compile(r"\n{3,}")

# A page's title is text from a stranger too, and it goes into every result.
MAX_TITLE_CHARS = 300

# A worker process that is still busy with one page after this time ends itself.
# The server ends it much earlier, if the server is still there.
MAX_SECONDS = 60


@dataclass
class Extraction:
    """Clean text, plus the receipt showing what was discarded.

    The class-body annotations below are load-bearing. A class that only sets
    attributes inside __init__ has no type hints for the SDK to read, and you
    get `outputSchema: null` with no warning at all.
    """

    url: str
    title: str
    text: str
    method: str
    raw_bytes: int
    clean_bytes: int
    reduction_percent: float
    word_count: int


def _tidy(text: str) -> str:
    """Collapse the whitespace an HTML-to-text pass leaves behind."""
    # A regular expression for the spaces at the end of a line looks harmless. But
    # on a long run of spaces inside a line, its time grows with the square.
    text = "\n".join(line.rstrip(" \t") for line in text.split("\n"))
    text = _BLANK_RUN.sub("\n\n", text)
    return text.strip()


def _try_trafilatura(html: str, url: str) -> str | None:
    """Article extraction. Options are fixed so the numbers are reproducible."""
    try:
        text = trafilatura.extract(
            html,
            url=url or None,
            output_format="txt",
            include_comments=False,
            include_links=False,
            include_images=False,
            include_tables=True,
            favor_precision=True,
        )
    except Exception as exc:  # pragma: no cover - trafilatura is well behaved
        log.warning("trafilatura raised on %s: %s", url or "<no url>", exc)
        return None
    return text


def _try_markdownify(html: str) -> str | None:
    """Whole-document fallback. Keeps more than we want, but keeps something."""
    try:
        soup = BeautifulSoup(html, "html.parser")
        for element in soup(list(_DROP_ELEMENTS)):
            element.decompose()
        return markdownify(str(soup), heading_style="ATX")
    except Exception as exc:  # pragma: no cover - markdownify is well behaved
        log.warning("markdownify raised: %s", exc)
        return None


def extract(html: str, *, url: str = "", title: str = "") -> Extraction:
    """Turn a page of HTML into the text worth spending context on.

    Args:
        html: The raw document, as the browser saw it after rendering.
        url: Used by trafilatura to resolve relative links, and reported back.
        title: The page title, if the fetcher already knows it.

    Returns:
        An `Extraction` carrying the clean text and the measured reduction.
    """
    raw_bytes = len(html.encode("utf-8"))

    text = _try_trafilatura(html, url)
    method = "trafilatura"

    if text is None or len(text.strip()) < MIN_USEFUL_CHARS:
        fallback = _try_markdownify(html)
        # Only accept the fallback if it actually did better. On a JavaScript
        # shell the fallback may find only the title; the word count, not the
        # method, is what shows that.
        if fallback is not None and len(fallback.strip()) > len((text or "").strip()):
            text = fallback
            method = "markdownify"

    text = _tidy(text or "")
    if not text:
        method = "empty"

    clean_bytes = len(text.encode("utf-8"))
    reduction = 0.0 if raw_bytes == 0 else (1 - clean_bytes / raw_bytes) * 100

    return Extraction(
        url=url,
        title=title[:MAX_TITLE_CHARS],
        text=text,
        method=method,
        raw_bytes=raw_bytes,
        clean_bytes=clean_bytes,
        reduction_percent=round(reduction, 1),
        word_count=len(text.split()),
    )


def serve(max_seconds: float = MAX_SECONDS) -> None:
    """The worker process: a page on each line that comes in, an extraction back."""
    # Ctrl-C in a terminal reaches this process too. The server will end it.
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    for line in sys.stdin.buffer:
        faulthandler.dump_traceback_later(max_seconds, exit=True)
        extraction = extract(**json.loads(line))
        faulthandler.cancel_dump_traceback_later()
        print(json.dumps(asdict(extraction)), flush=True)


if __name__ == "__main__":
    serve()
