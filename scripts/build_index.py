"""Build the search indexes of the manual: chunks.jsonl, then the ChromaDB collection.

Reads the PDF and faults.csv, writes data/processed/chunks.jsonl (versioned) and
rebuilds data/index/ (git-ignored). Needs Ollama with the embedding model.
"""

import argparse
import statistics
import time
from collections import Counter

from industrial_maintenance_assistant import config
from industrial_maintenance_assistant.data_tools.store import load_faults
from industrial_maintenance_assistant.knowledge.chunking import (
    build_chunks,
    word_count,
    write_chunks,
)
from industrial_maintenance_assistant.knowledge.index import build_index
from industrial_maintenance_assistant.knowledge.pdf_reader import read_manual


def main() -> None:
    """Build the chunks and the vector index, then print their statistics."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args()
    chunks = build_chunks(read_manual(), load_faults())
    write_chunks(chunks)
    print(f"Wrote {len(chunks)} chunks to {config.CHUNKS_JSONL}")
    print("Chunks per WP:", dict(Counter(chunk.wp for chunk in chunks)))
    print("Chunks per type:", dict(Counter(chunk.chunk_type for chunk in chunks)))
    words = [word_count(chunk.text) for chunk in chunks]
    print(
        f"Words per chunk: min {min(words)}, median {statistics.median(words):.0f}, "
        f"max {max(words)}"
    )
    start = time.perf_counter()
    count = build_index(chunks)
    print(
        f"Indexed {count} chunks in collection '{config.CHROMA_COLLECTION}' "
        f"({time.perf_counter() - start:.1f} s, model {config.EMBED_MODEL})"
    )


if __name__ == "__main__":
    main()
