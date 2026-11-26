"""Draft the fault table from the troubleshooting procedures of the manual (WP 0009).

Writes data/processed/faults_draft.csv (git-ignored). The draft is then checked by
hand against the PDF and saved as faults.csv, which this script never writes.
"""

import argparse
import csv
import re
from collections import Counter

from industrial_maintenance_assistant import config
from industrial_maintenance_assistant.knowledge.pdf_reader import PageText, read_manual

DRAFT_CSV = config.PROCESSED_DIR / "faults_draft.csv"
INDEX_WP = "0008"
PROCEDURES_WP = "0009"
COLUMNS = [
    "symptom_id",
    "system",
    "symptom",
    "step",
    "test_or_inspection",
    "corrective_action",
    "level",
    "wp",
    "page",
]

# WP 0008 lists the symptoms under system headers such as "ENGINE" or "COOLING SYSTEM".
_SYSTEM_HEADER = re.compile(r"ENGINE|[A-Z ]+ SYSTEM")
_INDEX_ENTRY = re.compile(r"Symptom (\d+)")
_SYMPTOM_NUMBER = re.compile(r"(\d+)\.\s*(.*)")
_STEP = re.compile(r"Step (\d+)\.\s*(.*)")
# Symptom 18 says "refer to" instead of "notify"; both send the job to the next level.
_NEXT_HIGHER = re.compile(r"(notify|refer to) next higher maintenance level", re.IGNORECASE)
END_MARK = "END OF WORK PACKAGE"


def wp_lines(pages: list[PageText], wp: str) -> list[tuple[int, str]]:
    """Return the (page, line) pairs of one work package, in reading order."""
    return [(page.page, line) for page in pages if page.wp == wp for line in page.text.splitlines()]


def systems_by_symptom(index_lines: list[tuple[int, str]]) -> dict[int, str]:
    """Map each symptom number to its system header in the troubleshooting index."""
    systems: dict[int, str] = {}
    system = None
    for _, line in index_lines:
        if _SYSTEM_HEADER.fullmatch(line):
            system = line
        elif (match := _INDEX_ENTRY.fullmatch(line)) and system:
            systems[int(match.group(1))] = system
    return systems


def parse_procedures(lines: list[tuple[int, str]]) -> list[dict]:
    """Parse WP 0009 with a state machine: SYMPTOM, TEST OR INSPECTION, CORRECTIVE ACTION.

    Args:
        lines: (page, line) pairs of WP 0009.

    Returns:
        One dict per test/inspection block with symptom_id, symptom, step, test,
        action (lists of text lines) and page (where the block starts). A block
        without "Step n." gets step 1.
    """
    blocks: list[dict] = []
    state = None
    symptom_id: int | None = None
    title: list[str] = []
    current: dict = {}
    for page, line in lines:
        if line == END_MARK:
            break
        if line == "SYMPTOM":
            state, symptom_id, title = "symptom", None, []
        elif line == "TEST OR INSPECTION":
            current = {"symptom_id": symptom_id, "symptom": " ".join(title), "step": None}
            current.update({"test": [], "action": [], "page": page})
            blocks.append(current)
            state = "test"
        elif line == "CORRECTIVE ACTION":
            state = "action"
        elif state == "symptom":
            symptom_id = _read_symptom_line(line, symptom_id, title)
        elif state == "test":
            _read_test_line(line, current)
        elif state == "action":
            current["action"].append(line)
    return blocks


def _read_symptom_line(line: str, symptom_id: int | None, title: list[str]) -> int | None:
    """Read the number (first line) or the title of a symptom; return the number."""
    match = _SYMPTOM_NUMBER.fullmatch(line) if symptom_id is None else None
    if match is None:
        title.append(line)
        return symptom_id
    if match.group(2):
        title.append(match.group(2))
    return int(match.group(1))


def _read_test_line(line: str, block: dict) -> None:
    """Add one line to the test text of a block, reading "Step n." on its first line."""
    match = _STEP.fullmatch(line) if not block["test"] else None
    if match:
        block["step"] = int(match.group(1))
        line = match.group(2)
    block["test"].append(line)


def to_rows(blocks: list[dict], systems: dict[int, str]) -> list[dict]:
    """Turn parsed blocks into rows of the draft CSV, texts joined on one line."""
    rows = []
    for block in blocks:
        action = " ".join(block["action"])
        rows.append(
            {
                "symptom_id": block["symptom_id"],
                "system": systems.get(block["symptom_id"], ""),
                "symptom": block["symptom"],
                "step": block["step"] or 1,
                "test_or_inspection": " ".join(block["test"]),
                "corrective_action": action,
                "level": "next_higher" if _NEXT_HIGHER.search(action) else "operator",
                "wp": PROCEDURES_WP,
                "page": block["page"],
            }
        )
    return rows


def main() -> None:
    """Parse WP 0008 and WP 0009, write the draft CSV and print a summary."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args()
    pages = read_manual()
    systems = systems_by_symptom(wp_lines(pages, INDEX_WP))
    rows = to_rows(parse_procedures(wp_lines(pages, PROCEDURES_WP)), systems)
    with DRAFT_CSV.open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=COLUMNS)
        writer.writeheader()
        writer.writerows(rows)
    steps = Counter(row["symptom_id"] for row in rows)
    levels = Counter(row["level"] for row in rows)
    print(f"Wrote {len(rows)} steps for {len(steps)} symptoms to {DRAFT_CSV}")
    print("Steps per symptom:", dict(sorted(steps.items())))
    print("Levels:", dict(levels))
    print("Systems:", dict(sorted(systems.items())))


if __name__ == "__main__":
    main()
