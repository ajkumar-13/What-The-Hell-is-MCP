"""Tests for the retrieval layer, with no MCP anywhere in the file.

`index.py` imports nothing from the SDK, so it can be tested as a plain library.
That separation is worth keeping: when a search result looks wrong, these tests
tell you whether the bug is in the ranking or in the protocol layer, and you do
not have to open a client to find out.
"""

from __future__ import annotations

import pytest

from knowledge_base.index import (
    KnowledgeIndex,
    excerpt_for,
    load_corpus,
    slugify,
    tokenize,
)


@pytest.fixture(scope="module")
def corpus():
    return load_corpus()


@pytest.fixture(scope="module")
def index(corpus):
    return KnowledgeIndex(corpus)


# --------------------------------------------------------------------------
# Loading
# --------------------------------------------------------------------------

def test_the_corpus_is_actually_committed(corpus):
    """The corpus is part of the deliverable, not a thing the reader supplies.

    A server that starts cleanly and answers every search with nothing looks
    exactly like a ranking bug and is usually a missing directory. This test is
    here so that failure mode can never reach a reader.
    """
    assert len(corpus) >= 5, "knowledge/ should contain the committed handbook"
    slugs = {d.slug for d in corpus}
    assert {"onboarding", "runbooks", "architecture", "faq", "snippets"} <= slugs


def test_every_document_has_a_title_and_a_summary(corpus):
    for document in corpus:
        assert document.title and not document.title.startswith("#")
        assert document.summary, f"{document.slug} has no summary paragraph"


def test_documents_are_split_into_sections(corpus):
    for document in corpus:
        assert len(document.sections) >= 3, f"{document.slug} barely split"
        for section in document.sections:
            assert section.heading
            assert section.anchor
            assert section.text.strip()


def test_missing_directory_yields_an_empty_corpus(tmp_path):
    """Absent input is not an exception. The server logs a warning and serves nothing."""
    assert load_corpus(tmp_path / "nope") == []


def test_an_empty_index_answers_rather_than_raising():
    empty = KnowledgeIndex([])
    assert empty.search("anything") == []
    assert empty.count_matches("anything") == 0
    assert empty.section_count == 0


# --------------------------------------------------------------------------
# Tokenising
# --------------------------------------------------------------------------

def test_tokenize_lowercases_and_drops_stopwords():
    assert tokenize("How do I roll BACK the gateway?") == ["roll", "back", "gateway"]


def test_tokenize_drops_single_characters():
    assert tokenize("a b c postgres 9 10") == ["postgres", "10"]


def test_slugify_is_stable_and_uri_safe():
    assert slugify("Database failover") == "database-failover"
    assert slugify("Elevated 5xx rate at the gateway") == "elevated-5xx-rate-at-the-gateway"
    # Stability matters: a pinned resource URI must keep resolving tomorrow.
    assert slugify("Database  failover!") == slugify("Database failover")


def test_the_same_word_is_found_in_either_case_and_either_spelling():
    """An accent can be part of the letter or a character of its own."""
    composed, decomposed = "Café", "CAFE\u0301"
    assert composed.casefold() != decomposed.casefold()
    assert tokenize(composed) == tokenize(decomposed) == ["café"]
    assert tokenize("Straße") == tokenize("STRASSE") == ["strasse"]


def test_combining_marks_stay_inside_the_word():
    """Hindi writes most vowels as marks. "हिन्दी" is one word."""
    assert tokenize("हिन्दी में") == [
        "हिन्दी",
        "में",
    ]


def test_slugify_keeps_other_scripts_and_is_never_empty():
    assert slugify("Λιμάνι & πλοία") == "λιμάνι-πλοία"
    # An empty anchor would make `get_doc` return the whole document.
    assert slugify("???") == "section"


# --------------------------------------------------------------------------
# Ranking
# --------------------------------------------------------------------------

def test_search_finds_the_right_section_not_just_the_right_file(index):
    hits = index.search("database failover promote replica", limit=3)
    assert hits, "no hits for a query the runbooks clearly answer"
    assert hits[0].slug == "runbooks"
    assert hits[0].heading == "Database failover"


def test_the_heading_boost_beats_a_short_passing_mention(index):
    """The regression that motivated `_HEADING_WEIGHT`.

    `architecture.md` mentions "managed failover" in passing, in the Postgres
    paragraph of its short "Data stores" section (three paragraphs, on
    Postgres, the stream and Redis, about 100 words). Without the boost that
    section out-scores the runbook section literally titled "Database
    failover", because it is short and BM25 rewards short matches. A section's heading is its most deliberate summary and has to
    count for more than a mention in passing.
    """
    hits = index.search("database failover", limit=5)
    assert hits[0].heading == "Database failover"
    assert hits[0].slug == "runbooks"


def test_search_ranks_the_incident_runbook_above_the_faq(index):
    """Both documents mention the reconciler. The runbook is the one to read."""
    hits = index.search("reconciler lag poison message quarantine", limit=5)
    top = hits[0]
    assert top.slug == "runbooks"
    assert "econcil" in top.heading


def test_search_crosses_documents(index):
    """The same query should be able to reach whichever document answers it."""
    idempotency = index.search("idempotency key retry double payment", limit=1)
    assert idempotency[0].slug in {"snippets", "faq"}

    boundaries = index.search("load-bearing boundaries design note", limit=1)
    assert boundaries[0].slug == "architecture"


def test_scores_are_positive_and_ordered(index):
    hits = index.search("secret vault rotation", limit=5)
    assert hits
    assert all(hit.score > 0 for hit in hits)
    assert [h.score for h in hits] == sorted((h.score for h in hits), reverse=True)


def test_limit_is_honored(index):
    assert len(index.search("the database", limit=2)) <= 2
    assert index.search("the database", limit=0) == []


def test_a_query_with_no_matches_returns_nothing(index):
    """An empty result is an answer, not an error."""
    assert index.search("quokka bioluminescence") == []
    assert index.count_matches("quokka bioluminescence") == 0


def test_an_empty_query_returns_nothing(index):
    assert index.search("") == []
    assert index.search("   the a of   ") == []


def test_total_matches_can_exceed_what_is_returned(index):
    """The distinction a model needs to decide whether to narrow its query."""
    total = index.count_matches("database")
    returned = len(index.search("database", limit=2))
    assert total >= returned
    assert total > 2


# --------------------------------------------------------------------------
# Excerpts
# --------------------------------------------------------------------------

def test_excerpt_prefers_the_paragraph_containing_the_terms():
    text = (
        "An opening paragraph about nothing in particular.\n"
        "\n"
        "The connection pool is created once at startup and closed at shutdown.\n"
    )
    got = excerpt_for(text, ["connection", "pool"])
    assert "connection pool" in got


def test_excerpt_is_bounded_and_cut_on_a_word_boundary():
    text = " ".join(["reconciliation"] * 400)
    got = excerpt_for(text, ["reconciliation"])
    assert len(got) < 400
    assert got.endswith("...")
    assert "reconcilia ..." not in got


def test_excerpt_is_a_single_line(index):
    """Multi-line excerpts wreck any client that renders hits in a list."""
    for hit in index.search("rollback deployment gateway", limit=5):
        assert "\n" not in hit.excerpt


def test_every_hit_carries_a_usable_excerpt(index):
    for hit in index.search("tls certificate expiry renew", limit=5):
        assert hit.excerpt.strip()


# --------------------------------------------------------------------------
# Addressing
# --------------------------------------------------------------------------

def test_a_hit_can_be_fetched_back_by_slug_and_anchor(index):
    """This is the contract that makes `search_docs` and `get_doc` compose."""
    hits = index.search("expired certificate mesh authority", limit=3)
    assert hits
    for hit in hits:
        section = index.section(hit.slug, hit.anchor)
        assert section is not None, f"{hit.slug}/{hit.anchor} did not resolve"
        assert section.heading == hit.heading


def test_unknown_identifiers_resolve_to_none(index):
    assert index.document("nope") is None
    assert index.section("runbooks", "nope") is None
    assert index.section("nope", "nope") is None


def write_document(folder, text):
    (folder / "guide.md").write_text(text, encoding="utf-8")
    return KnowledgeIndex(load_corpus(folder))


def test_equal_headings_get_different_anchors(tmp_path):
    index = write_document(
        tmp_path, "# Guide\n\n## Setup\n\nfirst alpha\n\n## Setup\n\nsecond bravo\n"
    )
    hit = index.search("bravo")[0]
    assert hit.anchor == "setup-2"
    assert index.section("guide", hit.anchor).text == "second bravo"
    assert index.section("guide", "setup").text == "first alpha"


def test_a_comment_in_a_code_block_is_not_a_heading(tmp_path):
    body = "```bash\n# DANGER: stop the writer first\n## step two\npg_ctl promote\n```\n\nafterwards"
    index = write_document(tmp_path, f"```\n# not the title\n```\n\n# Guide\n\n## Failover\n\n{body}\n\n# Notes\n\nlast\n")
    assert index.documents["guide"].title == "Guide"
    assert index.section("guide", "failover").text == body + "\n\n# Notes\n\nlast"
    assert "DANGER" in index.search("danger writer")[0].excerpt


def test_a_fence_ends_only_with_its_own_marks(tmp_path):
    body = "~~~~\n```\n## a\n~~~\n## b\n~~~~"
    index = write_document(tmp_path, f"# Guide\n\n## One\n\n{body}\n\n## Two\n\nend\n")
    assert [s.anchor for s in index.sections] == ["one", "two"]


def test_a_byte_order_mark_does_not_hide_the_title(tmp_path):
    (tmp_path / "guide.md").write_text("# Night shift\n\ntext\n", encoding="utf-8-sig")
    assert load_corpus(tmp_path)[0].title == "Night shift"


def test_a_file_that_is_not_utf8_is_named(tmp_path):
    (tmp_path / "old.md").write_bytes("# Café".encode("latin-1"))
    with pytest.raises(ValueError, match="old.md is not UTF-8"):
        load_corpus(tmp_path)


@pytest.mark.parametrize(
    "headings",
    [
        ["Setup", "Setup", "Setup 2"],
        ["Setup 2", "Setup", "Setup"],
        ["Setup", "Setup 2", "Setup", "Setup 2"],
    ],
)
def test_a_number_never_takes_the_anchor_of_a_real_heading(tmp_path, headings):
    body = "".join(f"## {h}\n\nword{i}\n\n" for i, h in enumerate(headings))
    index = write_document(tmp_path, "# Guide\n\n" + body)
    anchors = [s.anchor for s in index.sections]
    assert len(set(anchors)) == len(headings)
    assert anchors[headings.index("Setup")] == "setup"
    assert anchors[headings.index("Setup 2")] == "setup-2"
    for i in range(len(headings)):
        hit = index.search(f"word{i}")[0]
        assert index.section("guide", hit.anchor).text == f"word{i}"


@pytest.mark.parametrize(
    ("heading", "text", "query"),
    [
        ("Λιμάνι", "Το πλοίο φεύγει.", "λιμάνι"),
        ("Überstunden", "Montags für Ärzte.", "u\u0308berstunden ärzte"),
        ("रात की पाली", "डॉक्टर को बुलाएँ।", "डॉक्टर"),
    ],
    ids=["greek", "german", "hindi"],
)
def test_a_handbook_in_another_language_is_found_and_fetched(
    tmp_path, heading, text, query
):
    index = write_document(
        tmp_path, f"# Guide\n\n## Other\n\nplain words\n\n## {heading}\n\n{text}\n"
    )
    hits = index.search(query)
    assert [hit.heading for hit in hits] == [heading]
    assert index.section("guide", hits[0].anchor).text == text
