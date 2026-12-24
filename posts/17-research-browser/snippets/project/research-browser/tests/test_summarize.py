"""Summarization: the offline default, and never lying about which one ran.

Post 18's whole argument is that sampling is gone, so a server that wants a
model calls one directly -- which means it needs a real answer for the case
where there is no model configured, and an honest answer for the case where the
configured model fails.

Nothing here needs a network or an API key. The provider adapter is exercised
through an injected fake client, which is also how you would test it in a real
project.
"""

from __future__ import annotations

import asyncio
import sys

import pytest

from research_browser import __main__
from research_browser import summarize as module
from research_browser.summarize import (
    DEFAULT_MODEL,
    AnthropicSummarizer,
    ExtractiveSummarizer,
    Summary,
    default_summarizer,
    split_sentences,
    summarize,
)

TEXT = (
    "Extraction removes the boilerplate from a web page. "
    "The remaining article is still often too long for a context window. "
    "Boilerplate removal and summarization solve different halves of the same "
    "problem. "
    "A cache avoids paying for extraction twice in one session. "
    "Screenshots are useful when the answer is visual rather than textual. "
    "Citations matter because a claim with no source cannot be checked."
)


# --------------------------------------------------------------------------
# Sentence splitting
# --------------------------------------------------------------------------


def test_sentences_split_on_terminators_and_line_breaks() -> None:
    sentences = split_sentences("One. Two! Three?\n\nFour.")
    assert sentences == ["One.", "Two!", "Three?", "Four."]


def test_splitting_empty_text_gives_no_sentences() -> None:
    assert split_sentences("   \n  \n ") == []


# --------------------------------------------------------------------------
# The extractive default
# --------------------------------------------------------------------------


async def test_extractive_returns_sentences_from_the_source_verbatim() -> None:
    """The property post 18 leans on: every returned sentence is on the page."""
    summarizer = ExtractiveSummarizer()
    result = await summarizer.summarize(TEXT, max_sentences=3)

    assert result
    for sentence in split_sentences(result):
        assert sentence in TEXT


async def test_extractive_respects_the_sentence_budget() -> None:
    summarizer = ExtractiveSummarizer()
    assert len(split_sentences(await summarizer.summarize(TEXT, max_sentences=2))) == 2
    assert len(split_sentences(await summarizer.summarize(TEXT, max_sentences=4))) == 4


async def test_extractive_keeps_document_order() -> None:
    summarizer = ExtractiveSummarizer()
    result = await summarizer.summarize(TEXT, max_sentences=3)

    positions = [TEXT.index(s) for s in split_sentences(result)]
    assert positions == sorted(positions)


async def test_extractive_is_deterministic() -> None:
    """Identical input, identical output. Otherwise nothing downstream is testable."""
    summarizer = ExtractiveSummarizer()
    first = await summarizer.summarize(TEXT, max_sentences=3)
    second = await ExtractiveSummarizer().summarize(TEXT, max_sentences=3)

    assert first == second


async def test_focus_moves_the_selection() -> None:
    summarizer = ExtractiveSummarizer()
    neutral = await summarizer.summarize(TEXT, max_sentences=1)
    focused = await summarizer.summarize(TEXT, focus="citations", max_sentences=1)

    assert "Citations matter" in focused
    assert focused != neutral


async def test_short_text_comes_back_whole() -> None:
    summarizer = ExtractiveSummarizer()
    assert await summarizer.summarize("One sentence only.", max_sentences=5) == (
        "One sentence only."
    )


async def test_empty_text_summarizes_to_nothing() -> None:
    assert await ExtractiveSummarizer().summarize("", max_sentences=3) == ""


# --------------------------------------------------------------------------
# Provenance: what actually ran
# --------------------------------------------------------------------------


class FakeMessage:
    def __init__(self, text: str, stop_reason: str = "end_turn") -> None:
        self.content = [_FakeBlock(text)]
        self.stop_reason = stop_reason


class _FakeBlock:
    def __init__(self, text: str) -> None:
        self.type = "text"
        self.text = text


class FakeMessages:
    def __init__(
        self,
        reply: str | None = None,
        error: Exception | None = None,
        stop_reason: str = "end_turn",
    ) -> None:
        self.reply = reply
        self.error = error
        self.stop_reason = stop_reason
        self.calls: list[dict] = []

    async def create(self, **kwargs: object) -> FakeMessage:
        self.calls.append(dict(kwargs))
        if self.error is not None:
            raise self.error
        return FakeMessage(self.reply or "", self.stop_reason)


class FakeClient:
    def __init__(
        self,
        reply: str | None = None,
        error: Exception | None = None,
        stop_reason: str = "end_turn",
    ) -> None:
        self.messages = FakeMessages(reply, error, stop_reason)


async def test_a_successful_provider_call_is_labeled_as_the_provider() -> None:
    client = FakeClient(reply="A model wrote this.")
    provider = AnthropicSummarizer(model="claude-sonnet-5-6", client=client)

    result = await summarize(TEXT, summarizer=provider, max_sentences=3)

    assert isinstance(result, Summary)
    assert result.text == "A model wrote this."
    assert result.summarizer == "anthropic:claude-sonnet-5-6"
    assert result.requested == "anthropic:claude-sonnet-5-6"
    assert result.fell_back is False
    assert result.note == ""


async def test_a_failed_provider_call_is_never_labeled_as_the_provider() -> None:
    """The defect this module exists to not have.

    The first edition caught the exception, fell through to truncated text, and
    footered the result with "Summarized via MCP Sampling". The caller had no
    way to tell a model summary from a fallback.
    """
    client = FakeClient(error=RuntimeError("401 invalid x-api-key"))
    provider = AnthropicSummarizer(model="claude-sonnet-5-6", client=client)

    result = await summarize(TEXT, summarizer=provider, max_sentences=3)

    assert result.requested == "anthropic:claude-sonnet-5-6"
    assert result.summarizer == "extractive"
    assert result.fell_back is True
    assert "401 invalid x-api-key" in result.note
    # And the fallback text is real text, not an apology.
    assert result.text
    for sentence in split_sentences(result.text):
        assert sentence in TEXT


async def test_the_fallback_still_produces_a_usable_reduction() -> None:
    client = FakeClient(error=TimeoutError("read timed out"))
    provider = AnthropicSummarizer(model="claude-sonnet-5-6", client=client)

    result = await summarize(TEXT, summarizer=provider, max_sentences=2)

    assert result.input_words > result.summary_words
    assert result.reduction_percent > 0


@pytest.mark.parametrize(
    ("reply", "stop_reason", "reason"),
    [
        ("", "refusal", "stop_reason=refusal"),
        ("The council will", "refusal", "stop_reason=refusal"),
        ("The council will", "max_tokens", "stop_reason=max_tokens"),
        ("The council", "model_context_window_exceeded", "context_window_exceeded"),
        ("", "end_turn", "no text"),
        ("  \n ", "end_turn", "no text"),
    ],
)
async def test_a_reply_without_a_complete_summary_is_not_a_success(
    reply: str, stop_reason: str, reason: str
) -> None:
    """All of these arrive as HTTP 200, so nothing in the client raises."""
    client = FakeClient(reply=reply, stop_reason=stop_reason)
    provider = AnthropicSummarizer(client=client)

    result = await summarize(TEXT, summarizer=provider, max_sentences=2)

    assert result.fell_back is True
    assert result.summarizer == "extractive"
    assert reason in result.note
    assert len(split_sentences(result.text)) == 2
    assert all(sentence in TEXT for sentence in split_sentences(result.text))


async def test_a_provider_that_does_not_answer_is_given_up(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The limit lies outside the provider's package, so it covers its retries."""

    class Endless(FakeMessages):
        async def create(self, **kwargs: object) -> FakeMessage:
            while True:
                await asyncio.sleep(3600)

    monkeypatch.setattr(module, "PROVIDER_SECONDS", 0.05, raising=False)
    client = FakeClient()
    client.messages = Endless()
    provider = AnthropicSummarizer(client=client)

    result = await asyncio.wait_for(summarize(TEXT, summarizer=provider), 5)

    assert result.fell_back is True
    assert result.summarizer == "extractive"
    assert "no answer within" in result.note


async def test_the_provider_prompt_carries_the_focus_and_the_budget() -> None:
    client = FakeClient(reply="ok")
    provider = AnthropicSummarizer(model="claude-sonnet-5-6", client=client)

    await provider.summarize(TEXT, focus="citations", max_sentences=4)

    call = client.messages.calls[0]
    assert call["model"] == "claude-sonnet-5-6"
    prompt = call["messages"][0]["content"]
    assert "at most 4 sentences" in prompt
    assert "Focus on: citations" in prompt
    # With the current API version, either of them is a 400 on this model.
    assert "temperature" not in call
    assert "top_p" not in call


async def test_provider_reads_text_blocks_by_type_not_by_position() -> None:
    """`content[0]` is not guaranteed to be the text block."""

    class ThinkingFirst(FakeMessages):
        async def create(self, **kwargs: object) -> FakeMessage:
            message = FakeMessage("the summary")
            thinking = _FakeBlock("")
            thinking.type = "thinking"
            message.content.insert(0, thinking)
            return message

    client = FakeClient()
    client.messages = ThinkingFirst()
    provider = AnthropicSummarizer(model="claude-sonnet-5-6", client=client)

    assert await provider.summarize(TEXT) == "the summary"


# --------------------------------------------------------------------------
# Selection
# --------------------------------------------------------------------------


def test_no_key_means_no_network() -> None:
    """The default has to work on a machine that has never seen a credential."""
    assert default_summarizer(env={}).name == "extractive"


def test_an_explicit_override_beats_a_configured_key() -> None:
    env = {"ANTHROPIC_API_KEY": "sk-ant-not-a-real-key", "RESEARCH_BROWSER_SUMMARIZER": "extractive"}
    assert default_summarizer(env=env).name == "extractive"


@pytest.mark.parametrize("value", ["extractve", "off", "claude-sonnet-5-6"])
def test_an_unknown_override_is_refused_and_names_the_allowed_values(value: str) -> None:
    env = {"ANTHROPIC_API_KEY": "sk-ant-not-a-real-key", "RESEARCH_BROWSER_SUMMARIZER": value}
    with pytest.raises(ValueError, match="extractive, anthropic") as caught:
        default_summarizer(env=env)
    assert repr(value) in str(caught.value)


@pytest.mark.parametrize("value", ["", "  ", " Extractive "])
def test_an_empty_or_untidy_override_is_not_a_misspelt_one(value: str) -> None:
    assert default_summarizer(env={"RESEARCH_BROWSER_SUMMARIZER": value}).name == "extractive"


def test_the_server_does_not_start_with_an_unknown_override(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    started: list[str] = []
    monkeypatch.setattr(__main__.mcp, "run", lambda *a, **k: started.append("run"))
    monkeypatch.setattr(module, "_active", None)
    monkeypatch.setattr("sys.argv", ["research-browser"])
    monkeypatch.setenv("RESEARCH_BROWSER_SUMMARIZER", "extractve")

    with pytest.raises(SystemExit):
        __main__.main()

    assert started == []
    captured = capsys.readouterr()
    assert "extractive, anthropic" in captured.err
    assert captured.out == ""


def test_the_override_anthropic_without_the_package_is_refused(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # None in sys.modules makes `import anthropic` fail, installed or not.
    monkeypatch.setitem(sys.modules, "anthropic", None)
    env = {"RESEARCH_BROWSER_SUMMARIZER": "anthropic"}

    with pytest.raises(ValueError, match="package is not installed"):
        default_summarizer(env=env)


def test_the_default_model_is_a_current_one() -> None:
    assert DEFAULT_MODEL == "claude-sonnet-5-6"
    assert AnthropicSummarizer().name == "anthropic:claude-sonnet-5-6"


def test_a_key_selects_the_provider_when_the_sdk_is_installed() -> None:
    anthropic = pytest.importorskip(
        "anthropic", reason="the provider extra is optional and not installed here"
    )
    assert anthropic  # silence the unused-name warning

    env = {"ANTHROPIC_API_KEY": "sk-ant-not-a-real-key"}
    assert default_summarizer(env=env).name.startswith("anthropic:")


def test_a_key_without_the_sdk_degrades_to_extractive_rather_than_crashing() -> None:
    """A missing optional dependency must not take the server down."""
    try:
        import anthropic  # noqa: F401
    except ImportError:
        env = {"ANTHROPIC_API_KEY": "sk-ant-not-a-real-key"}
        assert default_summarizer(env=env).name == "extractive"
    else:
        pytest.skip("the anthropic package is installed, so this path cannot run")
