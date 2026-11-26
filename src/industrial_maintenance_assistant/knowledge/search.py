"""Contract functions of the knowledge layer: manual search and page rendering.

search_manual is an LLM tool of the agent (diagnose_agent); render_page feeds the
evidence cards of the Streamlit UI.
"""

from typing import TypedDict

import pymupdf

from industrial_maintenance_assistant import config

RENDER_DPI = 110


class ManualChunk(TypedDict):
    """One passage of the manual returned by search_manual.

    chunk_type is one of "description", "procedure", "troubleshooting", "table" or
    "figure". page is the 1-based PDF page where the passage starts.
    """

    chunk_id: str
    text: str
    wp: str
    wp_title: str
    page: int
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
        wp_title, page (PDF page), chunk_type and score (higher is more relevant).

    Raises:
        ValueError: If query is empty or k is outside 1..10.
        FileNotFoundError: If the search index has not been built.
    """
    # TODO(phase 5): replace stub
    chunks: list[ManualChunk] = [
        {
            "chunk_id": "wp0009-s11",
            "text": (
                "WP 0009 — Troubleshooting procedures\n"
                "Symptom 11. COOLANT TEMPERATURE indicator indicates engine overheating.\n"
                "Step 1. Check for generator set overload by checking the ammeter "
                "(PERCENT RATED CURRENT) on the control panel assembly, refer to WP 0004, "
                "Table 1. Corrective action: If unable to adjust, notify next higher "
                "maintenance level. Cause: Generator set overload.\n"
                "Step 2. Check coolant level. Corrective action: If low, add coolant, refer "
                "to WP 0015, Servicing. If full, go to Step 3. Cause: Low coolant level.\n"
                "Step 3. Check for low lubrication oil level. Corrective action: If necessary "
                "add oil, refer to LO 9-6115-642-12. If full, go to Step 4. "
                "Cause: Low oil level.\n"
                "Step 4. Check for obstruction in air intake system. Corrective action: If "
                "obstructions are found, remove debris. If no obstructions are found, go to "
                "Step 5. Cause: Air intake obstruction.\n"
                "Step 5. Check for loose fan belt. Corrective action: If loose, notify next "
                "higher maintenance level. Cause: Loose fan belt."
            ),
            "wp": "0009",
            "wp_title": "Troubleshooting procedures",
            "page": 77,
            "chunk_type": "troubleshooting",
            "score": 0.0325,
        },
        {
            "chunk_id": "wp0015-002",
            "text": (
                "WP 0015 — Cooling system: inspection, servicing\n"
                "SERVICING\n"
                "WARNING: Cooling system operates at high temperatures. Personal injury or "
                "death from burns or scalding could result from contact with high pressure "
                "steam and/or liquid.\n"
                "1. Shut down generator set, refer to WP 0005, Stopping Procedure.\n"
                "2. Open right side engine access door.\n"
                "3. Remove coolant recovery (overflow) bottle cap.\n"
                "4. Fill coolant recovery (overflow) bottle to HOT line if coolant is hot or "
                "to COLD line if coolant is cold, with proper coolant/antifreeze in "
                "accordance with Table 1.\n"
                "5. Install coolant recovery (overflow) bottle cap. Close right side engine "
                "access door."
            ),
            "wp": "0015",
            "wp_title": "Cooling system: inspection, servicing",
            "page": 105,
            "chunk_type": "procedure",
            "score": 0.0318,
        },
    ]
    return chunks[:k]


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
