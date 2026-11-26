"""Acceptance test of the manual search: chunk statistics and retrieval metrics on the gold set.

Compares BM25 alone, vectors alone and the hybrid search_manual (RRF) with hit@3 by work
package, hit@3 by page and MRR, on data/eval/retrieval_gold.jsonl. Needs Ollama and
the index (scripts/build_index.py).
"""

import argparse
import json
import random
from collections import Counter
from collections.abc import Callable

from industrial_maintenance_assistant import config
from industrial_maintenance_assistant.knowledge.index import load_chunks, rank_bm25, rank_vector
from industrial_maintenance_assistant.knowledge.search import MAX_K, search_manual

GOLD_JSONL = config.EVAL_DATA_DIR / "retrieval_gold.jsonl"
HIT_AT = 3
SAMPLE_SIZE = 5
SAMPLE_SEED = 42
PREVIEW_CHARS = 300
TARGET_HIT_AT_3 = 0.8

Ranker = Callable[[str], list[str]]


def rankers() -> dict[str, Ranker]:
    """The three retrieval methods, each returning chunk ids best first."""
    return {
        "BM25": lambda q: [chunk_id for chunk_id, _ in rank_bm25(q, MAX_K)],
        "vector": lambda q: [chunk_id for chunk_id, _ in rank_vector(q, MAX_K)],
        "hybrid": lambda q: [chunk["chunk_id"] for chunk in search_manual(q, k=MAX_K)],
    }


def load_gold() -> list[dict]:
    """Read the gold questions."""
    with GOLD_JSONL.open(encoding="utf-8") as file:
        return [json.loads(line) for line in file if line.strip()]


def evaluate(gold: list[dict], rank: Ranker, chunks: dict[str, dict]) -> dict:
    """Compute hit@3 by WP, hit@3 by page, MRR by WP and the WP rank of each question."""
    hits_wp = hits_page = 0
    reciprocal = 0.0
    ranks: list[int | None] = []
    for question in gold:
        ranked = rank(question["question"])
        wps = [chunks[chunk_id]["wp"] for chunk_id in ranked]
        pages = [chunks[chunk_id]["pages"] for chunk_id in ranked]
        first = wps.index(question["expected_wp"]) + 1 if question["expected_wp"] in wps else None
        ranks.append(first)
        hits_wp += first is not None and first <= HIT_AT
        hits_page += any(
            page in question["expected_pages"]
            for chunk_pages in pages[:HIT_AT]
            for page in chunk_pages
        )
        reciprocal += 1 / first if first else 0.0
    total = len(gold)
    return {
        "hit_wp": hits_wp / total,
        "hit_page": hits_page / total,
        "mrr": reciprocal / total,
        "ranks": ranks,
    }


def print_chunk_stats(chunks: dict[str, dict]) -> None:
    """Print WPs found, chunk counts by type and a seeded sample of chunks."""
    wps = sorted({chunk["wp"] for chunk in chunks.values()})
    print(f"Work packages found: {len(wps)} (expected 22)")
    print(f"Chunks: {len(chunks)}", dict(Counter(c["chunk_type"] for c in chunks.values())))
    print(f"\n{SAMPLE_SIZE} random chunks (seed {SAMPLE_SEED}):")
    for chunk_id in random.Random(SAMPLE_SEED).sample(sorted(chunks), SAMPLE_SIZE):
        chunk = chunks[chunk_id]
        preview = chunk["text"][:PREVIEW_CHARS].replace("\n", " | ")
        print(f"- {chunk_id} (WP {chunk['wp']}, p. {chunk['page']}): {preview}...")


def main() -> None:
    """Run the acceptance test and print the report."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args()
    chunks = load_chunks()
    gold = load_gold()
    print_chunk_stats(chunks)
    results = {name: evaluate(gold, rank, chunks) for name, rank in rankers().items()}
    print(f"\nGold questions: {len(gold)}, verified: {sum(q['verified'] for q in gold)}")
    print(f"\n{'method':8} | hit@{HIT_AT} WP | hit@{HIT_AT} page | MRR (WP)")
    for name, r in results.items():
        print(f"{name:8} | {r['hit_wp']:9.0%} | {r['hit_page']:11.0%} | {r['mrr']:.3f}")
    print("\nRank of the first chunk of the expected WP (- = not in top 10):")
    print(f"{'id':4} {'WP':5} " + " ".join(f"{name:>6}" for name in results))
    for i, question in enumerate(gold):
        cells = " ".join(f"{str(results[n]['ranks'][i] or '-'):>6}" for n in results)
        print(f"{question['id']:4} {question['expected_wp']:5} {cells}")
    verdict = "PASS" if results["hybrid"]["hit_wp"] >= TARGET_HIT_AT_3 else "FAIL"
    print(f"\nTarget hybrid hit@{HIT_AT} >= {TARGET_HIT_AT_3:.0%}: {verdict}")


if __name__ == "__main__":
    main()
