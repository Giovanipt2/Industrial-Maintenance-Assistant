"""Contract functions of the knowledge layer: manual search, page rendering, warnings.

search_manual is an LLM tool of the agent (diagnose_agent); render_page feeds the
evidence cards of the Streamlit UI; manual_warnings gives the agent's plan steps the
safety warnings of the work packages they refer to.
"""

import re
from collections import defaultdict
from typing import TypedDict

import pymupdf

from industrial_maintenance_assistant import config
from industrial_maintenance_assistant.knowledge.index import load_chunks, rank_bm25, rank_vector

RENDER_DPI = 110
MAX_K = 10
SCORE_DECIMALS = 4
_ADMONITIONS = ("WARNING", "CAUTION")
# A warning ends at a heading, a step number, a figure caption or a short Title Case subtitle.
_WARNING_END = re.compile(
    r"[A-Z][A-Z ,:;/&()'.\-–]*|\d+\.|Figure .*|[A-Z][a-z]+(?: [A-Z][a-z]+){0,3}"
)
# The last sentence of a warning states a consequence with a modal verb ("... could result
# in injury"); in the PMCS tables the next cell's text runs on after it ("Inspect for damage").
_CONSEQUENCE = re.compile(
    r"\b(injury|death|damage|burns|electrocution|hearing|explosion)\b", re.IGNORECASE
)
_MODAL = re.compile(r"\b(could|can|will|may|must)\b", re.IGNORECASE)
_SENTENCE = re.compile(r"[^.]+\.")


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


def manual_warnings(wp: str) -> list[str]:
    """Collect the WARNING and CAUTION texts of one work package, in reading order.

    Read from the chunks of the manual, without duplicates. Not an LLM tool: the agent
    attaches these texts to the plan steps that refer to the work package.

    Args:
        wp: Work package number, 4 digits (e.g. "0015").

    Returns:
        Texts such as "WARNING: Cooling system operates at high temperatures. ...";
        empty if the work package has no warning.
    """
    found: list[str] = []
    for chunk in load_chunks().values():
        if chunk["wp"] != wp:
            continue
        for warning in _admonitions(chunk["text"].split("\n")[1:]):
            if warning not in found:
                found.append(warning)
    return found


def _admonitions(lines: list[str]) -> list[str]:
    """Return "KIND: text" for each WARNING or CAUTION block among the lines of a chunk."""
    blocks = []
    for i, line in enumerate(lines):
        if line not in _ADMONITIONS:
            continue
        body = []
        for following in lines[i + 1 :]:
            if _WARNING_END.fullmatch(following):
                break
            body.append(following)
        text = _up_to_consequence(" ".join(body))
        if text:
            blocks.append(f"{line}: {text}")
    return blocks


def _up_to_consequence(text: str) -> str:
    """Keep the text up to its last sentence that states a consequence ("could result in...")."""
    sentences = [sentence.strip() for sentence in _SENTENCE.findall(text)]
    warning_like = [
        i for i, s in enumerate(sentences) if _CONSEQUENCE.search(s) and _MODAL.search(s)
    ]
    last = max(warning_like, default=None)
    return " ".join(sentences[: last + 1]) if last is not None else text.strip()
