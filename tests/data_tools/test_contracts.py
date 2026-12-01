"""Contract tests: exact keys, basic types and JSON safety of the data-layer functions.

The expected keys are written here from docs/Project_Definition.md §6.1, not imported
from the TypedDicts, so that a silent contract change fails. These tests must keep
passing when the stubs are replaced by the real implementations.
"""

import json
import re

import pytest

from industrial_maintenance_assistant.data_tools.tools import (
    asset_stats,
    check_parts,
    get_asset,
    lookup_fault_table,
    match_symptom,
    query_incidents,
)
from industrial_maintenance_assistant.knowledge.search import render_page, search_manual

# Exact types (not isinstance) so that bool is not accepted as int and numpy scalars,
# which subclass float, are rejected.
STR, INT, FLOAT, BOOL, DICT, LIST = (str,), (int,), (float,), (bool,), (dict,), (list,)
NONE = (type(None),)

DATE_PATTERN = re.compile(r"^\d{4}-\d{2}-\d{2}$")
WP_PATTERN = re.compile(r"^\d{4}$")
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
MANUAL_PAGES = 137

MANUAL_CHUNK = {
    "chunk_id": STR,
    "text": STR,
    "wp": STR,
    "wp_title": STR,
    "page": INT,
    "pages": LIST,
    "chunk_type": STR,
    "score": FLOAT,
}
ASSET = {
    "asset_id": STR,
    "model": STR,
    "location": STR,
    "in_service_date": STR,
    "operating_hours": INT,
}
FAULT_STEP = {
    "symptom_id": INT,
    "symptom": STR,
    "step": INT,
    "test_or_inspection": STR,
    "corrective_action": STR,
    "cause": STR,
    "parts": LIST,
    "level": STR,
    "wp": STR,
    "page": INT,
}
INCIDENT = {
    "incident_id": STR,
    "date": STR,
    "asset_id": STR,
    "type": STR,
    "symptom_id": INT + NONE,
    "step": INT + NONE,
    "symptom_text": STR,
    "cause": STR,
    "action": STR,
    "parts_used": STR,
    "downtime_h": FLOAT,
    "technician": STR,
    "wo_id": STR,
    "resolved": BOOL,
}
ASSET_STATS = {
    "failures_last_window": INT,
    "failures_by_symptom": DICT,
    "mtbf_days": FLOAT + NONE,
    "mttr_hours": FLOAT + NONE,
    "last_intervention": DICT + NONE,
    "repeat_failure": BOOL,
    "open_incidents": LIST,
}
OPEN_INCIDENT = {"date": STR, "symptom": STR + NONE, "cause": STR, "action": STR, "wo_id": STR}
LAST_INTERVENTION = {
    "date": STR,
    "type": STR,
    "symptom": STR + NONE,
    "cause": STR,
    "action": STR,
    "wo_id": STR,
    "resolved": BOOL,
}
SYMPTOM_CANDIDATE = {"symptom_id": INT, "symptom": STR, "similarity": FLOAT}
PART_AVAILABILITY = {
    "item": STR,
    "in_stock": BOOL,
    "quantity": INT + NONE,
    "lead_time_days": INT + NONE,
}


def _check_record(record: dict, schema: dict[str, tuple[type, ...]]) -> None:
    """Assert that record has exactly the schema's keys and each value an allowed type."""
    assert set(record) == set(schema), f"keys {sorted(record)} != {sorted(schema)}"
    for key, allowed in schema.items():
        value_type = type(record[key])
        assert value_type in allowed, f"{key}: {value_type.__name__} not in {allowed}"


def _check_json_safe(result: object) -> None:
    """Assert that result serialises to strict JSON (no NaN, no numpy or pandas types)."""
    json.dumps(result, allow_nan=False)


@pytest.mark.ollama
@pytest.mark.usefixtures("search_index")
def test_search_manual_contract() -> None:
    results = search_manual("engine overheating, coolant is full", k=5)
    assert isinstance(results, list)
    assert 1 <= len(results) <= 5
    for chunk in results:
        _check_record(chunk, MANUAL_CHUNK)
        assert WP_PATTERN.match(chunk["wp"])
        assert 1 <= chunk["page"] <= MANUAL_PAGES
        assert chunk["pages"][0] == chunk["page"] and all(type(p) in INT for p in chunk["pages"])
    _check_json_safe(results)


def test_render_page_returns_png() -> None:
    assert render_page(77).startswith(PNG_SIGNATURE)


@pytest.mark.parametrize("page", [0, MANUAL_PAGES + 1])
def test_render_page_rejects_out_of_range(page: int) -> None:
    with pytest.raises(ValueError):
        render_page(page)


@pytest.mark.ollama
def test_match_symptom_contract() -> None:
    candidates = match_symptom("the engine is overheating", k=3)
    assert isinstance(candidates, list) and 1 <= len(candidates) <= 3
    for candidate in candidates:
        _check_record(candidate, SYMPTOM_CANDIDATE)
    similarities = [candidate["similarity"] for candidate in candidates]
    assert similarities == sorted(similarities, reverse=True)
    _check_json_safe(candidates)


def test_get_asset_contract() -> None:
    asset = get_asset("GEN-03")
    assert asset is not None
    _check_record(asset, ASSET)
    assert DATE_PATTERN.match(asset["in_service_date"])
    _check_json_safe(asset)


def test_lookup_fault_table_contract() -> None:
    steps = lookup_fault_table(11)
    assert isinstance(steps, list) and steps
    for step in steps:
        _check_record(step, FAULT_STEP)
        assert WP_PATTERN.match(step["wp"])
        assert all(type(part) in STR for part in step["parts"])
        assert step["level"] in {"operator", "next_higher"}
    _check_json_safe(steps)


def test_query_incidents_contract() -> None:
    incidents = query_incidents("GEN-03")
    assert isinstance(incidents, list) and incidents
    for incident in incidents:
        _check_record(incident, INCIDENT)
        assert DATE_PATTERN.match(incident["date"])
    _check_json_safe(incidents)


def test_asset_stats_contract() -> None:
    stats = asset_stats("GEN-03")
    _check_record(stats, ASSET_STATS)
    for symptom, count in stats["failures_by_symptom"].items():
        assert type(symptom) in STR and type(count) in INT
    if stats["last_intervention"] is not None:
        _check_record(stats["last_intervention"], LAST_INTERVENTION)
        assert DATE_PATTERN.match(stats["last_intervention"]["date"])
    for incident in stats["open_incidents"]:
        _check_record(incident, OPEN_INCIDENT)
    _check_json_safe(stats)


def test_check_parts_contract() -> None:
    parts = check_parts(["antifreeze", "fan belt"])
    assert isinstance(parts, list) and len(parts) == 2
    for part in parts:
        _check_record(part, PART_AVAILABILITY)
    _check_json_safe(parts)
