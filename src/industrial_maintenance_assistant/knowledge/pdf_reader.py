"""Read the manual PDF page by page and clean the text of each work package (WP) page.

First step of the knowledge layer: the fault-table draft (WP 0009) and the chunking
of the other WPs both start from the pages returned by read_manual.
"""

import re
from dataclasses import dataclass
from pathlib import Path

import pymupdf

from industrial_maintenance_assistant import config

MANUAL_ID = "TM 9-6115-642-10"
BANNER = "OPERATOR MAINTENANCE"

# Exact phrases misspelled in the manual itself, fixed so that search finds them.
OCR_FIXES: dict[str, str] = {
    "circuit broker": "circuit breaker",
    "air clearer element": "air cleaner element",
    "Stater": "Starter",
    "operate and mainte the": "operate and maintain the",
}

# Kept in upper case when a WP title is converted to sentence case.
TITLE_ACRONYMS = ("PMCS", "COEI", "BII", "AAL")

_WP_NUMBER = re.compile(r"\d{4}")
# Footer label such as "0009-7", sometimes followed by " / (12 blank)".
_FOOTER_LABEL = re.compile(r"(\d{4}-\d+)(?: / \(\d+ blank\))?")
# The decorative border of WP 0007 is a dingbat font: PyMuPDF extracts it as runs of "F".
_BORDER = re.compile(r"[F❋]{10,}")
_CONTINUED = re.compile(r".*\s[–-]\s*CONTINUED", re.IGNORECASE)
_SPACES = re.compile(r"[ \t ]+")
# A word broken at a line end: either the next line starts in lower case ("main-|tenance"),
# or both parts are upper case and the next one has 3+ letters ("CUR-|RENT"). Codes such
# as MIL-L-2104, TAMMS-A or D-D080 keep their hyphen.
_HYPHEN_BREAK = re.compile(r"(?<=[A-Za-z])-\n(?=[a-z])|(?<=[A-Z])-\n(?=[A-Z]{3})")
_ACRONYM = re.compile(rf"\b({'|'.join(TITLE_ACRONYMS)})\b", re.IGNORECASE)


@dataclass(frozen=True)
class PageText:
    """Cleaned text of one manual page that belongs to a work package.

    Attributes:
        page: 1-based PDF page number.
        wp: Work package number, 4 digits (e.g. "0009").
        label: Printed page label from the footer (e.g. "0009-7").
        text: Cleaned text, one line per extracted line.
    """

    page: int
    wp: str | None
    label: str | None
    text: str


def read_manual(pdf_path: Path = config.MANUAL_PDF) -> list[PageText]:
    """Extract and clean the pages of the manual that belong to a work package.

    Front matter, chapter dividers, blank pages and back matter have no WP header
    and are skipped.

    Args:
        pdf_path: Path of the manual PDF.

    Returns:
        The WP pages, in page order.

    Raises:
        FileNotFoundError: If pdf_path does not exist.
    """
    # pymupdf raises its own error (a RuntimeError), so check the path first.
    if not pdf_path.is_file():
        raise FileNotFoundError(f"Manual PDF not found: {pdf_path}")
    pages = []
    with pymupdf.open(pdf_path) as doc:
        for number, page in enumerate(doc, start=1):
            # Default mode keeps the reading order of the blocks; sort=True mixes the
            # two columns of the INITIAL SETUP boxes on the same line.
            raw = page.get_text("text")
            lines = _significant_lines(raw)
            wp = _header_wp(lines)
            if wp is None:
                continue
            pages.append(
                PageText(page=number, wp=wp, label=_footer_label(lines), text=clean_page_text(raw))
            )
    return pages


def clean_page_text(raw: str) -> str:
    """Remove the page furniture of the manual and repair the text of one page.

    Drops the header (manual id and WP number), the footer label, the decorative
    border of WP 0007, the "OPERATOR MAINTENANCE" banner and the "– CONTINUED"
    titles; joins words hyphenated at a line end (see _HYPHEN_BREAK); normalises
    spaces; applies OCR_FIXES.

    Args:
        raw: Text of one page as extracted by PyMuPDF.

    Returns:
        Cleaned text, one line per extracted line, without empty lines.
    """
    kept = []
    previous = ""
    for line in _significant_lines(raw):
        if not _is_page_furniture(line, previous):
            kept.append(line)
        previous = line
    text = _HYPHEN_BREAK.sub("", "\n".join(kept))
    for wrong, right in OCR_FIXES.items():
        text = re.sub(rf"\b{re.escape(wrong)}\b", right, text)
    return text


def wp_titles(pages: list[PageText]) -> dict[str, str]:
    """Get the title of each work package from the first line of its first page.

    Args:
        pages: Pages returned by read_manual.

    Returns:
        Map from WP number to its title in sentence case,
        e.g. {"0015": "Cooling system: inspection, servicing"}.
    """
    titles: dict[str, str] = {}
    for page in sorted(pages, key=lambda p: p.page):
        if page.wp is not None and page.wp not in titles:
            titles[page.wp] = _sentence_case(page.text.split("\n", 1)[0])
    return titles


def _significant_lines(raw: str) -> list[str]:
    """Split raw page text into stripped lines, without empty lines or border lines."""
    lines = (_SPACES.sub(" ", line).strip() for line in raw.splitlines())
    return [line for line in lines if line and not _BORDER.fullmatch(line)]


def _header_wp(lines: list[str]) -> str | None:
    """Return the WP number printed under the manual id at the top of a page, if any."""
    for current, following in zip(lines, lines[1:], strict=False):
        if current == MANUAL_ID:
            return following if _WP_NUMBER.fullmatch(following) else None
    return None


def _footer_label(lines: list[str]) -> str | None:
    """Return the printed page label (e.g. "0012-1"), without the "(2 blank)" note."""
    for line in lines:
        match = _FOOTER_LABEL.fullmatch(line)
        if match:
            return match.group(1)
    return None


def _is_page_furniture(line: str, previous: str) -> bool:
    """Tell whether a line is a header, footer, banner or "– CONTINUED" title."""
    return (
        line == MANUAL_ID
        or (previous == MANUAL_ID and _WP_NUMBER.fullmatch(line) is not None)
        or _FOOTER_LABEL.fullmatch(line) is not None
        or line == BANNER
        or _CONTINUED.fullmatch(line) is not None
    )


def _sentence_case(title: str) -> str:
    """Convert an upper-case title to sentence case, keeping TITLE_ACRONYMS."""
    lowered = title.strip().lower()
    sentence = lowered[:1].upper() + lowered[1:]
    return _ACRONYM.sub(lambda match: match.group(1).upper(), sentence)
