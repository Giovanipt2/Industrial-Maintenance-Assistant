"""Tests of the manual search: input validation, tokenizer, rank fusion and retrieval."""

import pytest

from industrial_maintenance_assistant.knowledge.index import tokenize
from industrial_maintenance_assistant.knowledge.search import (
    _reciprocal_rank_fusion,
    search_manual,
)


@pytest.mark.parametrize("k", [0, 11])
def test_search_manual_rejects_bad_k(k: int) -> None:
    with pytest.raises(ValueError):
        search_manual("coolant level", k=k)


def test_search_manual_rejects_empty_query() -> None:
    with pytest.raises(ValueError):
        search_manual("   ")


def test_tokenize_keeps_codes_whole() -> None:
    assert tokenize("Use MIL-A-46153 antifreeze, oil 15/40, see 0009-7.") == [
        "use",
        "mil-a-46153",
        "antifreeze",
        "oil",
        "15/40",
        "see",
        "0009-7",
    ]


def test_rrf_favours_chunks_ranked_by_both_retrievers() -> None:
    fused = _reciprocal_rank_fusion([("a", 1), ("b", 2)], [("b", 1), ("c", 2)])
    assert [chunk_id for chunk_id, _ in fused] == ["b", "a", "c"]
    assert fused[0][1] == pytest.approx(1 / 62 + 1 / 61)


@pytest.mark.ollama
@pytest.mark.usefixtures("search_index")
def test_overheating_with_full_coolant_finds_symptom_11() -> None:
    top3 = [
        chunk["chunk_id"] for chunk in search_manual("engine overheating, coolant is full", k=3)
    ]
    assert "wp0009-s11" in top3
