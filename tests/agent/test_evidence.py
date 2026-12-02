"""Tests of the evidence records, the history signals and the cited sources (GEN-03 demo)."""

from industrial_maintenance_assistant.agent import evidence as ev
from industrial_maintenance_assistant.data_tools.tools import (
    asset_stats,
    lookup_fault_table,
    query_incidents,
)

GEN03 = {"asset_id": "GEN-03"}


def gen03_evidence() -> list[dict]:
    """Evidence of the demo investigation: fault table, statistics and history of GEN-03."""
    return [
        *ev.evidence_records("lookup_fault_table", {"symptom_id": 11}, lookup_fault_table(11)),
        *ev.evidence_records("asset_stats", GEN03, asset_stats("GEN-03")),
        *ev.evidence_records("query_incidents", GEN03, query_incidents("GEN-03")),
    ]


def test_records_keep_the_citable_fields() -> None:
    records = gen03_evidence()
    assert {record["source"] for record in records} == {"fault_table", "asset_stats", "incidents"}
    step = next(record for record in records if record["source"] == "fault_table")
    assert step.keys() == {"source", "symptom_id", "step", "cause", "level", "wp", "page"}
    assert ev.evidence_records("render_page", {}, b"png") == []


def test_history_signals_point_at_the_fan_belt() -> None:
    signals = ev.history_signals(gen03_evidence(), 11, lookup_fault_table(11))
    assert len(signals) == 2
    assert signals[0].startswith("Open incident WO-0115 (2026-09-16): 'Loose fan belt'")
    assert signals[0].endswith("It is the cause of step 5.")
    assert signals[1].startswith("'Coolant topped up' was done 3 times for this symptom")
    assert signals[1].endswith(
        "each time for 'Low coolant level' (step 2), and the symptom came back."
    )


def test_history_signals_stay_silent_for_another_symptom() -> None:
    assert ev.history_signals(gen03_evidence(), 4, lookup_fault_table(4)) == []


def test_sources_are_distinct() -> None:
    cited = ev.sources(gen03_evidence() * 2)
    assert len(cited) == len(set(cited))
    assert "open WO-0115 (Loose fan belt)" in cited
    assert "failure statistics of GEN-03 (asset_stats)" in cited
    assert "INC-0126 (2026-10-21, Low coolant level)" in cited
