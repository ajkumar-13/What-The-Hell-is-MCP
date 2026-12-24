"""What does it change when a heading counts three times? (Post 23, Section 2)

The script ranks the sections of the handbook for the query "database failover".
It does so three times: with the heading counted once, three times as in the
project, and thirty times. Before that it prints the size of the handbook.

Look at which section stands in first place, and at how the scores move. No MCP is
involved: the ranking is ordinary Python and can be examined by itself.
"""

from __future__ import annotations

import inspect
import sys
from pathlib import Path

sys.dont_write_bytecode = True  # leave no __pycache__ behind in the project
ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "posts" / "23-multi-client" / "snippets" / "project" / "knowledge-base" / "src"))

import importlib  # noqa: E402
import logging  # noqa: E402

logging.disable(logging.INFO)  # the package logs its startup line at INFO on stderr

# The package re-exports an `index` object, so the module is fetched by its full name.
index_module = importlib.import_module("knowledge_base.index")
KnowledgeIndex = index_module.KnowledgeIndex
load_corpus = index_module.load_corpus

QUERY = "database failover"


def ranking(weight: int, documents) -> None:
    original = index_module._HEADING_WEIGHT
    index_module._HEADING_WEIGHT = weight
    try:
        index = KnowledgeIndex(documents)
    finally:
        index_module._HEADING_WEIGHT = original
    print(f"heading weight {weight}:")
    for rank, hit in enumerate(index.search(QUERY, limit=3), start=1):
        print(f"  {rank}. [{hit.score:>6.2f}] {hit.slug} / {hit.heading}")


def main() -> None:
    documents = load_corpus()
    index = KnowledgeIndex(documents)
    words = sum(d.word_count for d in documents)
    print(f"corpus: {len(documents)} documents, {index.section_count} sections, "
          f"{index.term_count} distinct terms, {words:,} words")
    print(f"documents: {', '.join(d.slug for d in documents)}")
    ranking_lines = len(inspect.getsource(KnowledgeIndex).splitlines())
    print(f"class KnowledgeIndex (indexing and BM25 ranking): {ranking_lines} source lines")
    print(f"project _HEADING_WEIGHT = {index_module._HEADING_WEIGHT}, "
          f"k1 = {index_module._K1}, b = {index_module._B}")
    print()
    print(f'query: "{QUERY}"')
    for weight in (1, index_module._HEADING_WEIGHT, 30):
        ranking(weight, documents)


if __name__ == "__main__":
    main()
