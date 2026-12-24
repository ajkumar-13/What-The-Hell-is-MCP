"""Post 18, Sections 4, 5 and 6: the default without a model, the provider, and the label.

It prints, in this order:

- which summariser is chosen in four environments. They are dictionaries written here,
  so a real key on this machine is never read;
- three sentences that the extractive summariser picks from a text of six;
- what happens to a heading when sentences are joined with a space, and with a newline;
- the provider's adapter with stubs: one answers, one sends a block first that is not
  text, one raises an error, as an expired key would, and two send no complete summary.

Look at the results of the last three: `summarizer` says what ran, and `requested` what was asked for.
No provider is contacted, and the anthropic package need not be installed.
"""

from __future__ import annotations

import asyncio
import importlib.util
import json
import logging
import sys
from dataclasses import asdict
from pathlib import Path

sys.dont_write_bytecode = True  # leave no __pycache__ behind in the projects
ROOT = Path(__file__).resolve().parents[3]
PROJECT = ROOT / "posts" / "17-research-browser" / "snippets" / "project" / "research-browser"
sys.path[:0] = [str(PROJECT / "src"), str(PROJECT / "tests")]

from conftest import read_fixture  # noqa: E402

from research_browser.extract import extract  # noqa: E402
from research_browser.summarize import (  # noqa: E402
    AnthropicSummarizer,
    ExtractiveSummarizer,
    default_summarizer,
    split_sentences,
    summarize,
)

# The same six sentences the project's tests/test_summarize.py uses.
TEXT = (
    "Extraction removes the boilerplate from a web page. "
    "The remaining article is still often too long for a context window. "
    "Boilerplate removal and summarization solve different halves of the same "
    "problem. "
    "A cache avoids paying for extraction twice in one session. "
    "Screenshots are useful when the answer is visual rather than textual. "
    "Citations matter because a claim with no source cannot be checked."
)
FAKE_KEY = "sk-ant-not-a-real-key"


class Warnings(logging.Handler):
    def __init__(self) -> None:
        super().__init__(logging.WARNING)
        self.lines: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.lines.append(f"{record.levelname} {record.name}: {record.getMessage()}")


class Block:
    def __init__(self, kind: str, text: str) -> None:
        self.type = kind
        self.text = text


class StubMessages:
    """Plays the provider: records each request and gives a prepared answer. Nothing leaves the process."""

    def __init__(
        self,
        blocks: list[Block] | None = None,
        error: Exception | None = None,
        stop_reason: str = "end_turn",
    ) -> None:
        self.blocks = blocks or []
        self.error = error
        self.stop_reason = stop_reason
        self.calls: list[dict] = []

    async def create(self, **kwargs: object) -> object:
        self.calls.append(kwargs)
        if self.error is not None:
            raise self.error
        reply = {"content": list(self.blocks), "stop_reason": self.stop_reason}
        return type("Message", (), reply)()


class StubClient:
    def __init__(self, messages: StubMessages) -> None:
        self.messages = messages


async def main() -> None:
    warnings = Warnings()
    logging.getLogger("research-browser.summarize").addHandler(warnings)

    print("== which summarizer the environment selects ==")
    print(f"anthropic package installed: {importlib.util.find_spec('anthropic') is not None}")
    for label, env in (
        ("no variables at all", {}),
        ("a key, and the override set to extractive",
         {"ANTHROPIC_API_KEY": FAKE_KEY, "RESEARCH_BROWSER_SUMMARIZER": "extractive"}),
        ("a key, package missing", {"ANTHROPIC_API_KEY": FAKE_KEY}),
        ("a key, and the override misspelt",
         {"ANTHROPIC_API_KEY": FAKE_KEY, "RESEARCH_BROWSER_SUMMARIZER": "extractve"}),
    ):
        warnings.lines.clear()
        try:
            chosen = default_summarizer(env=env).name
        except ValueError as exc:
            chosen = f"refused\n{'':42}    {exc}"
        print(f"{label:42} -> {chosen}")
        for line in warnings.lines:
            print(f"{'':42}    logged: {line}")

    print("\n== the extractive default, three sentences of six ==")
    first = await ExtractiveSummarizer().summarize(TEXT, max_sentences=3)
    second = await ExtractiveSummarizer().summarize(TEXT, max_sentences=3)
    print(first)
    print(f"identical on a second run: {first == second}")
    print(f"every sentence is in the source: {all(s in TEXT for s in split_sentences(first))}")
    positions = [TEXT.index(s) for s in split_sentences(first)]
    print(f"in document order: {positions == sorted(positions)}")

    print("\n== why the sentences are joined with a newline ==")
    article = extract(read_fixture("article.html"), url="https://example.com/blog/what-a-page-costs")
    sentences = split_sentences(article.text)
    at = next(i for i, s in enumerate(sentences) if not s.endswith((".", "!", "?")) and i > 0)
    pair = sentences[at : at + 2]
    print(f"two consecutive units of the article fixture: {pair}")
    print(f"space-joined, split again:   {split_sentences(' '.join(pair))}")
    print(f"newline-joined, split again: {split_sentences(chr(10).join(pair))}")

    print("\n== the provider adapter, on a stub client that answers ==")
    messages = StubMessages([Block("text", "A model wrote this.")])
    provider = AnthropicSummarizer(client=StubClient(messages))
    result = await summarize(TEXT, summarizer=provider, max_sentences=3)
    print(f"summarizer={result.summarizer!r} requested={result.requested!r} "
          f"fell_back={result.fell_back} note={result.note!r}")
    call = messages.calls[0]
    print(f"request keys: {sorted(call)}")
    print(f"output_config: {call['output_config']}, max_tokens: {call['max_tokens']}")
    print(f"temperature sent: {'temperature' in call}, top_p sent: {'top_p' in call}")

    print("\n== a reply whose first content block is not text ==")
    messages = StubMessages([Block("thinking", ""), Block("text", "the summary")])
    provider = AnthropicSummarizer(client=StubClient(messages))
    print(f"content types: {[b.type for b in messages.blocks]} -> summary {await provider.summarize(TEXT)!r}")

    print("\n== the provider adapter, on a stub client that raises ==")
    warnings.lines.clear()
    messages = StubMessages(error=RuntimeError("401 invalid x-api-key"))
    provider = AnthropicSummarizer(client=StubClient(messages))
    result = await summarize(TEXT, summarizer=provider, max_sentences=3)
    print(json.dumps(asdict(result), indent=2))
    for line in warnings.lines:
        print(f"logged: {line}")

    print("\n== two replies that arrive as a success, and are not a summary ==")
    for reason, blocks in (("refusal", []), ("max_tokens", [Block("text", "Extraction removes")])):
        messages = StubMessages(blocks, stop_reason=reason)
        provider = AnthropicSummarizer(client=StubClient(messages))
        result = await summarize(TEXT, summarizer=provider, max_sentences=3)
        print(f"{reason}: summarizer={result.summarizer!r} fell_back={result.fell_back}")
        print(f"  note: {result.note}")


asyncio.run(main())
