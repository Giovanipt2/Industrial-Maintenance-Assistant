"""Tests of the history tools (query_incidents, asset_stats) over the committed incident log.

Expected values are computed here from incidents.csv with pandas, independently of the
SQL and pandas code of the tools.
"""

from datetime import timedelta

import pandas as pd
import pytest

from industrial_maintenance_assistant import config
from industrial_maintenance_assistant.data_tools.tools import asset_stats, query_incidents

AS_OF = config.AS_OF_DATE


@pytest.fixture(scope="module")
def log() -> pd.DataFrame:
    """The committed incident log, all columns as text."""
    return pd.read_csv(config.INCIDENTS_CSV, dtype=str, keep_default_na=False)


def test_query_incidents_filters_and_orders(log: pd.DataFrame) -> None:
    since = (AS_OF - timedelta(days=365)).isoformat()
    incidents = query_incidents("GEN-03", symptom_id=11, since=since, limit=100)
    expected = log[
        (log["asset_id"] == "GEN-03") & (log["symptom_id"] == "11") & (log["date"] >= since)
    ].sort_values(["date", "incident_id"], ascending=False)
    assert [i["incident_id"] for i in incidents] == list(expected["incident_id"])
    assert all(i["asset_id"] == "GEN-03" and i["symptom_id"] == 11 for i in incidents)


def test_query_incidents_limit_newest_first(log: pd.DataFrame) -> None:
    incidents = query_incidents("GEN-05", limit=3)
    newest = log[log["asset_id"] == "GEN-05"].sort_values(["date", "incident_id"]).iloc[::-1]
    assert [i["incident_id"] for i in incidents] == list(newest["incident_id"][:3])


def test_query_incidents_returns_the_open_fan_belt_incident() -> None:
    [belt] = [i for i in query_incidents("GEN-03", limit=100) if not i["resolved"]]
    assert (belt["symptom_id"], belt["step"]) == (12, 2)
    assert belt["action"] == "Fan belt worn, replacement requested"


def test_query_incidents_accepts_loose_asset_ids() -> None:
    assert query_incidents("third generator", limit=5) == query_incidents("GEN-03", limit=5)


@pytest.mark.parametrize(
    "kwargs",
    [
        {"asset_id": "GEN-09"},
        {"asset_id": "GEN-03", "since": "26-11-01"},
        {"asset_id": "GEN-03", "since": "2026-02-30"},
        {"asset_id": "GEN-03", "limit": 0},
        {"asset_id": "GEN-03", "limit": 101},
    ],
)
def test_query_incidents_rejects_bad_input(kwargs: dict) -> None:
    with pytest.raises(ValueError):
        query_incidents(**kwargs)


def test_gen03_has_three_overheating_events_in_180_days() -> None:
    stats = asset_stats("GEN-03", window_days=180)
    overheating = "COOLANT TEMPERATURE indicator indicates engine overheating."
    assert stats["failures_by_symptom"][overheating] == 3
    assert stats["repeat_failure"] is True


def test_gen05_mtbf_lower_than_gen02() -> None:
    assert asset_stats("GEN-05")["mtbf_days"] < asset_stats("GEN-02")["mtbf_days"]


def test_gen06_has_no_mtbf() -> None:
    stats = asset_stats("GEN-06")
    assert stats["failures_last_window"] == 1 and stats["mtbf_days"] is None


def test_gen03_last_intervention(log: pd.DataFrame) -> None:
    last = log[log["asset_id"] == "GEN-03"].sort_values(["date", "incident_id"]).iloc[-1]
    stats = asset_stats("GEN-03")
    assert stats["last_intervention"]["wo_id"] == last["wo_id"]
    assert stats["last_intervention"]["date"] == last["date"]


def test_asset_stats_counts_match_the_log(log: pd.DataFrame) -> None:
    start = (AS_OF - timedelta(days=365)).isoformat()
    window = log[(log["asset_id"] == "GEN-02") & (log["type"] == "corrective")]
    window = window[(window["date"] >= start) & (window["date"] <= AS_OF.isoformat())]
    stats = asset_stats("GEN-02")
    assert stats["failures_last_window"] == len(window)
    assert sum(stats["failures_by_symptom"].values()) == len(window)
    assert stats["mttr_hours"] == round(window["downtime_h"].astype(float).mean(), 1)


@pytest.mark.parametrize("window_days", [0, 1096])
def test_asset_stats_rejects_bad_window(window_days: int) -> None:
    with pytest.raises(ValueError):
        asset_stats("GEN-03", window_days=window_days)


def test_open_incidents_show_the_fan_belt_of_gen03() -> None:
    [belt] = asset_stats("GEN-03", window_days=30)["open_incidents"]
    assert belt["cause"] == "Loose fan belt" and belt["date"] == "2026-09-16"
    assert belt["action"] == "Fan belt worn, replacement requested"


@pytest.mark.parametrize("asset_id", ["GEN-01", "GEN-02", "GEN-04", "GEN-05", "GEN-06"])
def test_other_machines_have_no_open_incident(asset_id: str) -> None:
    assert asset_stats(asset_id)["open_incidents"] == []
