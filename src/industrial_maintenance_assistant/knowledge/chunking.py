"""Cut the manual into chunks for retrieval and save them to chunks.jsonl.

WP 0009 gives one chunk per symptom, built from the checked fault table; the other
work packages are cut at their headings and packed into chunks of 250-600 words.
"""

import json
import re
from collections import defaultdict
from dataclasses import asdict, dataclass
from pathlib import Path

import pandas as pd

from industrial_maintenance_assistant import config
from industrial_maintenance_assistant.knowledge.pdf_reader import PageText, wp_titles

MIN_WORDS = 250
MAX_WORDS = 600
TROUBLESHOOTING_WP = "0009"
END_MARKS = {"END OF TASK", "END OF WORK PACKAGE"}

# Chunk type by work package (WP 0009 is "troubleshooting").
_WP_TYPES = {
    **dict.fromkeys(["0001", "0002", "0003", "0008"], "description"),
    **dict.fromkeys([f"{n:04d}" for n in [4, 5, 6, 7, *range(10, 19)]], "procedure"),
    **dict.fromkeys(["0019", "0020", "0021", "0022"], "table"),
    TROUBLESHOOTING_WP: "troubleshooting",
}
# An upper-case line without digits: a section heading, a warning or a table header.
_HEADING = re.compile(r"[A-Z][A-Z ,:;/&()'.\-–]*")
_SENTENCE_END = re.compile(r"[.:;]$")
# In WP 0009, the line after "SYMPTOM" starts with the symptom number: "11. COOLANT ...".
_SYMPTOM_NUMBER = re.compile(r"(\d+)\.")

Line = tuple[int, str]  # (page, text)


@dataclass(frozen=True)
class Chunk:
    """One retrievable passage of the manual.

    Attributes:
        chunk_id: "wp0015-002", or "wp0009-s11" for the troubleshooting of symptom 11.
        text: First line "WP 0015 — <title>", then the passage.
        wp: Work package, 4 digits.
        wp_title: Title of the work package.
        page: 1-based PDF page where the passage starts.
        pages: Every PDF page the passage covers, in order (pages[0] == page).
        chunk_type: description, procedure, troubleshooting or table.
    """

    chunk_id: str
    text: str
    wp: str
    wp_title: str
    page: int
    pages: list[int]
    chunk_type: str


def build_chunks(pages: list[PageText], faults: pd.DataFrame) -> list[Chunk]:
    """Cut the manual into chunks, in work package order.

    Args:
        pages: Pages returned by read_manual.
        faults: The fault table (store.load_faults()), source of the WP 0009 chunks.

    Returns:
        The chunks of all 22 work packages; none crosses two work packages.
    """
    titles = wp_titles(pages)
    chunks: list[Chunk] = []
    for wp, title in titles.items():
        if wp == TROUBLESHOOTING_WP:
            chunks.extend(_troubleshooting_chunks(faults, title, _symptom_pages(pages)))
            continue
        lines = [(p.page, line) for p in pages if p.wp == wp for line in p.text.splitlines()]
        # The first line is the WP title, already in the header of every chunk.
        for number, part in enumerate(_pack(_sections(lines[1:])), start=1):
            chunks.append(_chunk(f"wp{wp}-{number:03d}", wp, title, part))
    return chunks


def write_chunks(chunks: list[Chunk], path: Path = config.CHUNKS_JSONL) -> None:
    """Save the chunks as JSON lines, in order, so that the file is deterministic."""
    with path.open("w", encoding="utf-8") as file:
        for chunk in chunks:
            file.write(json.dumps(asdict(chunk), ensure_ascii=False) + "\n")


def header(wp: str, title: str) -> str:
    """First line of every chunk, e.g. "WP 0015 — Cooling system: inspection, servicing"."""
    return f"WP {wp} — {title}"


def word_count(text: str) -> int:
    """Number of words of a chunk text, without its header line."""
    return len(text.split("\n", 1)[-1].split())


def _troubleshooting_chunks(
    faults: pd.DataFrame, title: str, symptom_pages: dict[int, list[int]]
) -> list[Chunk]:
    """One chunk per symptom: title, then each step with its corrective action and cause."""
    chunks = []
    for symptom_id, steps in faults.groupby("symptom_id", sort=True):
        first = steps.iloc[0]
        lines = [
            header(TROUBLESHOOTING_WP, title),
            f"Symptom {symptom_id} ({first.get('system', first['symptom'])}): {first['symptom']}",
        ]
        lines += [
            f"Step {s['step']}. {s['test_or_inspection']} Corrective action: {s.get('corrective_action', '')} Cause: {s.get('cause', 'unknown')}."
            for _, s in steps.sort_values("step").iterrows()
        ]
        chunks.append(
            Chunk(
                chunk_id=f"wp{TROUBLESHOOTING_WP}-s{symptom_id}",
                text="\n".join(lines),
                wp=TROUBLESHOOTING_WP,
                wp_title=title,
                page=int(re.search(r"\d+", str(first["page"])).group()),
                pages=symptom_pages[int(symptom_id)],
                chunk_type=_WP_TYPES[TROUBLESHOOTING_WP],
            )
        )
    return chunks


def _symptom_pages(pages: list[PageText]) -> dict[int, list[int]]:
    """Read from the PDF text the pages each WP 0009 symptom covers.

    faults.csv only keeps the page where each step starts; a corrective action can
    continue on the next page.
    """
    spans: dict[int, set[int]] = defaultdict(set)
    current: int | None = None
    after_header = False
    for page in pages:
        if page.wp != TROUBLESHOOTING_WP:
            continue
        for line in page.text.splitlines():
            if line == "SYMPTOM":
                after_header = True
                continue
            if after_header and (match := _SYMPTOM_NUMBER.match(line)):
                current = int(match.group(1))
            after_header = False
            if current is not None:
                spans[current].add(page.page)
    return {symptom_id: sorted(span) for symptom_id, span in spans.items()}


def _is_heading(line: str) -> bool:
    """Tell whether a line is an upper-case heading (not an END mark)."""
    return (
        bool(_HEADING.fullmatch(line))
        and re.search(r"[A-Z]{3}", line) is not None
        and line not in END_MARKS
    )


def _sections(lines: list[Line]) -> list[list[Line]]:
    """Split the lines of a WP before each run of upper-case heading lines.

    A run starts a section: a heading with its text, a warning with the step it
    protects, or a table with its header.
    """
    sections: list[list[Line]] = []
    previous_heading = False
    for page, line in lines:
        heading = _is_heading(line)
        if not sections or (heading and not previous_heading):
            sections.append([])
        sections[-1].append((page, line))
        previous_heading = heading
    return sections


def _pack(sections: list[list[Line]]) -> list[list[Line]]:
    """Group consecutive sections into parts of MIN_WORDS to MAX_WORDS words.

    A part is closed at a section boundary once it holds MIN_WORDS. A part that grows
    beyond MAX_WORDS is cut after a sentence. A short last part is merged into the
    previous one when both fit in MAX_WORDS.
    """
    parts: list[list[Line]] = []
    current: list[Line] = []
    for section in sections:
        if current and _words(current) >= MIN_WORDS:
            parts.append(current)
            current = []
        current = current + section
        if _words(current) > MAX_WORDS:
            *full, current = _split_long(current)
            parts.extend(full)
    if current:
        parts.append(current)
    if len(parts) > 1 and _words(parts[-1]) < MIN_WORDS:
        if _words(parts[-2]) + _words(parts[-1]) <= MAX_WORDS:
            parts[-2:] = [parts[-2] + parts[-1]]
    return parts


def _split_long(section: list[Line]) -> list[list[Line]]:
    """Split a section longer than MAX_WORDS, preferably after a line ending a sentence."""
    pieces: list[list[Line]] = []
    current: list[Line] = []
    last_end = -1
    for page, line in section:
        if current and _words(current) + len(line.split()) > MAX_WORDS:
            cut = last_end + 1 if last_end >= 0 else len(current)
            pieces.append(current[:cut])
            current = current[cut:]
            last_end = -1
        current.append((page, line))
        if _SENTENCE_END.search(line):
            last_end = len(current) - 1
    if current:
        pieces.append(current)
    return pieces


def _words(lines: list[Line]) -> int:
    """Number of words in a list of lines."""
    return sum(len(line.split()) for _, line in lines)


def _chunk(chunk_id: str, wp: str, title: str, lines: list[Line]) -> Chunk:
    """Build a chunk from its lines: header first, page of the first line."""
    text = "\n".join([header(wp, title), *(line for _, line in lines)])
    pages = sorted({page for page, _ in lines})
    return Chunk(chunk_id, text, wp, title, lines[0][0], pages, _WP_TYPES[wp])
