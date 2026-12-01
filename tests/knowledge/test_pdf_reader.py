"""Tests of the manual reader: WP detection, page ranges, cleaning and WP titles."""

import re
from pathlib import Path

import pytest

from industrial_maintenance_assistant.knowledge.pdf_reader import (
    PageText,
    clean_page_text,
    read_manual,
    wp_titles,
)

EXPECTED_TITLES = {
    "0001": "General information",
    "0002": "Equipment description and data",
    "0003": "Theory of operation",
    "0004": "Description and use of operator controls and indicators",
    "0005": "Operation under usual conditions",
    "0006": "Operation under unusual conditions",
    "0007": "Emergency information",
    "0008": "Troubleshooting index",
    "0009": "Troubleshooting procedures",
    "0010": "PMCS introduction",
    "0011": "PMCS, including lubrication instructions",
    "0012": "Generator set: inspection and service",
    "0013": "Batteries: inspection, servicing",
    "0014": "Air cleaner assembly: inspection, servicing",
    "0015": "Cooling system: inspection, servicing",
    "0016": "Fuel tank: servicing",
    "0017": "Fuel filter/water separator: inspection, servicing",
    "0018": "Lubrication system: inspection, servicing",
    "0019": "References",
    "0020": "Components of end item (COEI) and basic issue items (BII) lists",
    "0021": "Additional authorization list (AAL)",
    "0022": "Expendable and durable items list",
}


@pytest.fixture(scope="module")
def pages() -> list[PageText]:
    """Read the manual once for the whole module."""
    return read_manual()


@pytest.fixture(scope="module")
def all_lines(pages: list[PageText]) -> list[str]:
    """All cleaned lines of the manual."""
    return [line for page in pages for line in page.text.splitlines()]


def test_finds_22_work_packages(pages: list[PageText]) -> None:
    assert {page.wp for page in pages} == {f"{n:04d}" for n in range(1, 23)}


def test_wp_0009_spans_pages_71_to_81(pages: list[PageText]) -> None:
    assert [page.page for page in pages if page.wp == "0009"] == list(range(71, 82))


def test_no_header_or_border_left(all_lines: list[str]) -> None:
    # The manual id may appear in content (it is an item of WP 0020), never alone as a header.
    assert "TM 9-6115-642-10" not in all_lines
    assert not any("❋" in line or re.fullmatch(r"F{10,}", line) for line in all_lines)


def test_no_continued_title_left(all_lines: list[str]) -> None:
    assert not any(re.search(r"[–-]\s*CONTINUED$", line, re.IGNORECASE) for line in all_lines)


def test_line_end_hyphenation_is_joined(pages: list[PageText]) -> None:
    text = "\n".join(page.text for page in pages)
    assert "main- tenance" not in text and "main-\ntenance" not in text
    assert "maintenance level" in text
    assert "PERCENT RATED CURRENT" in text and "operate and maintain the" in text


def test_titles_match_the_manual(pages: list[PageText]) -> None:
    assert wp_titles(pages) == EXPECTED_TITLES


def test_clean_page_text_on_sample() -> None:
    raw = (
        "TM 9-6115-642-10\n0012\n0012-1 / (2 blank)\nOPERATOR MAINTENANCE\n"
        "SERVICING – CONTINUED\nUse oil MIL-L-2104 and notify next higher main-\n"
        "tenance level.  Check the circuit broker.\nRead PERCENT RATED CUR-\nRENT.\n"
        "Fill in form (TAMMS-\nA).\n"
    )
    assert clean_page_text(raw) == (
        "Use oil MIL-L-2104 and notify next higher maintenance level. Check the circuit breaker.\n"
        "Read PERCENT RATED CURRENT.\n"
        "Fill in form (TAMMS-\nA)."
    )


def test_read_manual_missing_file() -> None:
    with pytest.raises(FileNotFoundError):
        read_manual(Path("does-not-exist.pdf"))
