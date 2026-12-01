"""Contract functions of the knowledge layer: manual search and page rendering.

search_manual is an LLM tool of the agent (diagnose_agent); render_page feeds the
evidence cards of the Streamlit UI.
"""

from collections import defaultdict
from typing import TypedDict

import pymupdf

from industrial_maintenance_assistant import config
from industrial_maintenance_assistant.knowledge.index import load_chunks, rank_bm25, rank_vector

RENDER_DPI = 110
MAX_K = 10
SCORE_DECIMALS = 4


class ManualChunk(TypedDict):
    """One passage of the manual returned by search_manual.

    chunk_type is one of "description", "procedure", "troubleshooting" or "table".
    page is the 1-based PDF page where the passage starts; pages lists every page
    it covers (cite these).
    """

    chunk_id: str
    text: str
    wp: str
    wp_title: str
    page: int
    pages: list[int]
    chunk_type: str
    score: float


def search_manual(query: str, k: int = config.SEARCH_TOP_K) -> list[ManualChunk]:
    """Search the generator manual (TM 9-6115-642-10) for passages about a question.

    Use it to find procedures, warnings, specifications or troubleshooting steps,
    and cite the work package and page of each passage you rely on.

    Args:
        query: What to look for, in plain English, e.g. "how to add coolant".
        k: Number of passages to return, from 1 to 10.

    Returns:
        Passages, best first. Each has chunk_id, text, wp (work package, e.g. "0015"),
        wp_title, page (first PDF page), pages (all PDF pages of the passage),
        chunk_type and score (higher is more relevant).

    Raises:
        ValueError: If query is empty or k is outside 1..10.
        FileNotFoundError: If the search index has not been built.
    """
    if not query.strip():
        raise ValueError("query must not be empty: describe what to look for in the manual.")
    if not 1 <= k <= MAX_K:
        raise ValueError(f"k must be between 1 and {MAX_K}, got {k}.")
    chunks = load_chunks()
    fused = _reciprocal_rank_fusion(
        rank_bm25(query, config.SEARCH_CANDIDATES), rank_vector(query, config.SEARCH_CANDIDATES)
    )
    return [
        {
            "chunk_id": chunk_id,
            "text": chunks[chunk_id]["text"],
            "wp": chunks[chunk_id]["wp"],
            "wp_title": chunks[chunk_id]["wp_title"],
            "page": chunks[chunk_id]["page"],
            "pages": chunks[chunk_id]["pages"],
            "chunk_type": chunks[chunk_id]["chunk_type"],
            "score": round(score, SCORE_DECIMALS),
        }
        for chunk_id, score in fused[:k]
    ]


def render_page(page: int) -> bytes:
    """Render one page of the manual as a PNG image, for the UI evidence cards.

    Args:
        page: 1-based PDF page number, as in the page field of search results.

    Returns:
        PNG image bytes, rendered at RENDER_DPI.

    Raises:
        ValueError: If page is outside 1..number of pages of the manual.
    """
    with pymupdf.open(config.MANUAL_PDF) as doc:
        if not 1 <= page <= doc.page_count:
            raise ValueError(f"Page {page} is out of range. Valid pages: 1-{doc.page_count}.")
        return doc[page - 1].get_pixmap(dpi=RENDER_DPI).tobytes("png")


def _reciprocal_rank_fusion(*rankings: list[tuple[str, int]]) -> list[tuple[str, float]]:
    """Fuse rankings with RRF: score = sum of 1 / (RRF_K + rank) over the rankings.

    Only ranks are summed, so BM25 scores and cosine similarities, which have
    different scales, never need to be compared. Ties are broken by chunk_id.
    """
    scores: dict[str, float] = defaultdict(float)
    for ranking in rankings:
        for chunk_id, rank in ranking:
            scores[chunk_id] += 1 / (config.RRF_K + rank)
    return sorted(scores.items(), key=lambda item: (-item[1], item[0]))
