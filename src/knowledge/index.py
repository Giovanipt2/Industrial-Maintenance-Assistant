"""Build and load the two search indexes of the manual: ChromaDB (vectors) and BM25 (words).

build_index runs offline (scripts/build_index.py); search_manual uses rank_bm25 and
rank_vector, whose rankings it fuses.
"""

import json
import re
from functools import lru_cache

import chromadb
import numpy as np
from chromadb.config import Settings
from chromadb.errors import NotFoundError
from langchain_ollama import OllamaEmbeddings
from rank_bm25 import BM25Okapi

from industrial_maintenance_assistant import config
from industrial_maintenance_assistant.knowledge.chunking import Chunk

BUILD_COMMAND = "uv run python scripts/build_index.py"
EMBED_BATCH_SIZE = 16
# Lower-case words and codes, keeping inner hyphens, slashes and dots:
# "MIL-A-46153", "9-6115-642-10", "15/40", "0009-7".
_TOKEN = re.compile(r"[a-z0-9]+(?:[-/.][a-z0-9]+)*")


def tokenize(text: str) -> list[str]:
    """Split text into lower-case BM25 tokens, keeping hyphenated codes whole."""
    return _TOKEN.findall(text.lower())


def build_index(chunks: list[Chunk]) -> int:
    """Rebuild the ChromaDB collection of the manual from the chunks.

    The collection uses cosine distance; each chunk is embedded with
    nomic-embed-text and the document prefix.

    Args:
        chunks: Chunks from build_chunks.

    Returns:
        Number of chunks in the collection.
    """
    client = _client()
    try:
        client.delete_collection(config.CHROMA_COLLECTION)
    except NotFoundError:
        pass  # First build: nothing to delete.
    collection = client.create_collection(
        config.CHROMA_COLLECTION,
        embedding_function=None,
        configuration={"hnsw": {"space": "cosine"}},
    )
    for start in range(0, len(chunks), EMBED_BATCH_SIZE):
        batch = chunks[start : start + EMBED_BATCH_SIZE]
        collection.add(
            ids=[chunk.chunk_id for chunk in batch],
            embeddings=embedder().embed_documents(
                [config.EMBED_DOCUMENT_PREFIX + chunk.text for chunk in batch]
            ),
            documents=[chunk.text for chunk in batch],
            metadatas=[
                {"wp": c.wp, "wp_title": c.wp_title, "page": c.page, "chunk_type": c.chunk_type}
                for c in batch
            ],
        )
    return collection.count()


@lru_cache(maxsize=1)
def embedder() -> OllamaEmbeddings:
    """Return the Ollama embedding client, created once (lru_cache)."""
    return OllamaEmbeddings(model=config.EMBED_MODEL, base_url=config.OLLAMA_BASE_URL)


@lru_cache(maxsize=1)
def load_chunks() -> dict[str, dict]:
    """Load chunks.jsonl once (lru_cache), keyed by chunk_id, in file order.

    Raises:
        FileNotFoundError: If chunks.jsonl has not been built.
    """
    if not config.CHUNKS_JSONL.is_file():
        raise FileNotFoundError(f"{config.CHUNKS_JSONL} not found. Run: {BUILD_COMMAND}")
    with config.CHUNKS_JSONL.open(encoding="utf-8") as file:
        chunks = [json.loads(line) for line in file if line.strip()]
    return {chunk["chunk_id"]: chunk for chunk in chunks}


@lru_cache(maxsize=1)
def get_bm25() -> tuple[list[str], BM25Okapi]:
    """Build the BM25 index over the chunk texts, once (lru_cache).

    Returns:
        The chunk ids, in index order, and the BM25Okapi index.
    """
    chunks = load_chunks()
    return list(chunks), BM25Okapi([tokenize(chunk["text"]) for chunk in chunks.values()])


@lru_cache(maxsize=1)
def get_collection() -> chromadb.Collection:
    """Open the ChromaDB collection of the manual, once (lru_cache).

    Raises:
        FileNotFoundError: If the index has not been built.
    """
    if not config.INDEX_DIR.is_dir():
        raise FileNotFoundError(f"Search index not found. Run: {BUILD_COMMAND}")
    try:
        return _client().get_collection(config.CHROMA_COLLECTION)
    except NotFoundError as error:
        raise FileNotFoundError(f"Search index not found. Run: {BUILD_COMMAND}") from error


def rank_bm25(query: str, n: int) -> list[tuple[str, int]]:
    """Rank chunks by BM25 score (keyword search).

    Args:
        query: Search text.
        n: Maximum number of chunks.

    Returns:
        (chunk_id, rank) pairs, rank 1 first; chunks sharing no word with the query
        are left out.
    """
    ids, bm25 = get_bm25()
    scores = bm25.get_scores(tokenize(query))
    order = [i for i in np.argsort(-scores, kind="stable") if scores[i] > 0][:n]
    return [(ids[i], rank) for rank, i in enumerate(order, start=1)]


def rank_vector(query: str, n: int) -> list[tuple[str, int]]:
    """Rank chunks by cosine similarity of embeddings (semantic search).

    Args:
        query: Search text.
        n: Maximum number of chunks.

    Returns:
        (chunk_id, rank) pairs, rank 1 first.
    """
    collection = get_collection()
    vector = embedder().embed_query(config.EMBED_QUERY_PREFIX + query)
    result = collection.query(
        query_embeddings=[vector], n_results=min(n, collection.count()), include=[]
    )
    return [(chunk_id, rank) for rank, chunk_id in enumerate(result["ids"][0], start=1)]


def _client() -> chromadb.ClientAPI:
    """Open the persistent ChromaDB client in config.INDEX_DIR, without telemetry."""
    return chromadb.PersistentClient(
        path=str(config.INDEX_DIR), settings=Settings(anonymized_telemetry=False)
    )
