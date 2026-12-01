"""Tests of the chunking of the manual and of the committed chunks.jsonl."""

import json
from collections import defaultdict
from dataclasses import asdict

import pytest

from industrial_maintenance_assistant import config
from industrial_maintenance_assistant.data_tools.store import load_faults
from industrial_maintenance_assistant.knowledge.chunking import (
    MAX_WORDS,
    MIN_WORDS,
    Chunk,
    build_chunks,
    header,
    word_count,
)
from industrial_maintenance_assistant.knowledge.pdf_reader import read_manual


@pytest.fixture(scope="module")
def chunks() -> list[Chunk]:
    """Chunks built from the PDF and the fault table."""
    return build_chunks(read_manual(), load_faults())


def test_every_work_package_has_a_chunk(chunks: list[Chunk]) -> None:
    assert {chunk.wp for chunk in chunks} == {f"{n:04d}" for n in range(1, 23)}


def test_one_troubleshooting_chunk_per_symptom(chunks: list[Chunk]) -> None:
    ids = [chunk.chunk_id for chunk in chunks if chunk.chunk_type == "troubleshooting"]
    assert ids == [f"wp0009-s{n}" for n in range(1, 20)]
    overheating = next(chunk for chunk in chunks if chunk.chunk_id == "wp0009-s11")
    assert overheating.page == 77 and "Cause: Loose fan belt." in overheating.text


def test_pages_cover_the_whole_passage(chunks: list[Chunk]) -> None:
    by_id = {chunk.chunk_id: chunk for chunk in chunks}
    for chunk in chunks:
        assert chunk.pages[0] == chunk.page and chunk.pages == sorted(set(chunk.pages))
    # Step 5.3 starts on page 73 but its corrective action is on page 74.
    assert by_id["wp0009-s5"].pages == [73, 74]
    assert by_id["wp0009-s11"].pages == [77]
    assert by_id["wp0013-001"].pages == [101, 102]


def test_chunk_ids_are_unique(chunks: list[Chunk]) -> None:
    ids = [chunk.chunk_id for chunk in chunks]
    assert len(ids) == len(set(ids))


def test_every_chunk_starts_with_its_header(chunks: list[Chunk]) -> None:
    for chunk in chunks:
        assert chunk.text.split("\n", 1)[0] == header(chunk.wp, chunk.wp_title)


def test_chunk_sizes_within_range_except_last_of_each_wp(chunks: list[Chunk]) -> None:
    by_wp: dict[str, list[Chunk]] = defaultdict(list)
    for chunk in chunks:
        if chunk.chunk_type != "troubleshooting":
            by_wp[chunk.wp].append(chunk)
    for wp_chunks in by_wp.values():
        for chunk in wp_chunks:
            assert word_count(chunk.text) <= MAX_WORDS, chunk.chunk_id
        for chunk in wp_chunks[:-1]:
            assert word_count(chunk.text) >= MIN_WORDS, chunk.chunk_id


def test_committed_chunks_file_is_up_to_date(chunks: list[Chunk]) -> None:
    with config.CHUNKS_JSONL.open(encoding="utf-8") as file:
        committed = [json.loads(line) for line in file if line.strip()]
    assert committed == [asdict(chunk) for chunk in chunks]
