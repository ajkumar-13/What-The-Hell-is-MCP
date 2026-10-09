"""Post 23, section 2: what the heading boost changes in the knowledge base's ranking.

Run from the series root:
    uv run python posts/23-multi-client/snippets/heading_boost.py

Imports the retrieval layer from code/23-knowledge-base/src (no MCP is involved:
`index.py` imports nothing from the SDK), prints the size of the committed
corpus and of the ranking code, then ranks the query "database failover" three
times: with the heading counted once (raw BM25 over heading and body), with the
project's `_HEADING_WEIGHT` of 3, and with a weight of 30. Nothing is written.
"""

from __future__ import annotations

import inspect
import sys
from pathlib import Path

sys.dont_write_bytecode = True  # leave no __pycache__ behind in code/
ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "code" / "23-knowledge-base" / "src"))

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
