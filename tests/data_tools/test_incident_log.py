"""Tests of the committed incident log: planted patterns and referential integrity.

The checks are written here independently of scripts/generate_incidents.py, so that
a bug in the generator cannot hide itself.
"""

import re
from contextlib import closing
from datetime import timedelta

import pandas as pd
import pytest

from industrial_maintenance_assistant import config
from industrial_maintenance_assistant.data_tools.database import INCIDENT_COLUMNS
from industrial_maintenance_assistant.data_tools.store import (
    connect_incidents,
    load_assets,
    load_faults,
    load_inventory,
)

AS_OF = config.AS_OF_DATE


def _days_ago(days: int) -> str:
    """ISO date `days` days before AS_OF_DATE."""
    return (AS_OF - timedelta(days=days)).isoformat()


@pytest.fixture(scope="module")
def log() -> pd.DataFrame:
    """The committed incident log, all columns as text."""
    return pd.read_csv(config.INCIDENTS_CSV, dtype=str, keep_default_na=False)


@pytest.fixture(scope="module")
def corrective(log: pd.DataFrame) -> pd.DataFrame:
    """Corrective records, with integer symptom_id/step and a datetime column."""
    rows = log[log["type"] == "corrective"].astype({"symptom_id": int, "step": int})
    return rows.assign(day=pd.to_datetime(rows["date"]))


def test_columns_and_ids(log: pd.DataFrame) -> None:
    assert list(log.columns) == INCIDENT_COLUMNS
    numbers = range(1, len(log) + 1)
    assert list(log["incident_id"]) == [f"INC-{n:04d}" for n in numbers]
    assert list(log["wo_id"]) == [f"WO-{n:04d}" for n in numbers]
    assert list(log["date"]) == sorted(log["date"])


def test_referential_integrity(log: pd.DataFrame, corrective: pd.DataFrame) -> None:
    faults = load_faults().set_index(["symptom_id", "step"])
    keys = list(zip(corrective["symptom_id"], corrective["step"], strict=True))
    assert all(key in faults.index for key in keys)
    assert [faults.loc[key, "cause"] for key in keys] == list(corrective["cause"])
    assert not {(1, 2), (10, 2)} & set(keys), "diagnostic-only steps are never a cause"
    items = set(load_inventory()["item"])
    used = {part for parts in log["parts_used"] if parts for part in parts.split("; ")}
    assert used <= items
    in_service = dict(zip(load_assets()["asset_id"], load_assets()["in_service_date"], strict=True))
    assert set(log["asset_id"]) == set(in_service)
    assert (log["date"] >= log["asset_id"].map(in_service)).all()
    assert log["date"].max() <= AS_OF.isoformat()


def test_gen03_demo_pattern(corrective: pd.DataFrame) -> None:
    gen03 = corrective[corrective["asset_id"] == "GEN-03"]
    recent = gen03[gen03["date"] >= _days_ago(180)]
    overheating = recent[recent["symptom_id"] == 11]
    assert list(overheating["date"]) == [_days_ago(170), _days_ago(110), _days_ago(40)]
    assert set(overheating["step"]) == {2}
    assert set(overheating["action"]) == {"Coolant topped up"}
    assert set(overheating["parts_used"]) == {"Antifreeze (MIL-A-46153)"}
    belt = gen03[gen03["date"] == _days_ago(75)]
    assert list(zip(belt["symptom_id"], belt["step"], belt["resolved"], strict=True)) == [
        (12, 2, "False")
    ]
    assert belt["action"].iloc[0] == "Fan belt worn, replacement requested"


def test_fan_belt_is_the_only_open_incident(log: pd.DataFrame) -> None:
    assert list(log[log["resolved"] == "False"]["date"]) == [_days_ago(75)]


def test_gen01_low_oil_pressure_then_sudden_stop_twice(corrective: pd.DataFrame) -> None:
    gen01 = corrective[corrective["asset_id"] == "GEN-01"]
    stops = gen01[gen01["symptom_id"] == 4]["day"]
    pairs = sum(
        any(12 <= (stop - low_oil).days <= 16 for stop in stops)
        for low_oil in gen01[gen01["symptom_id"] == 10]["day"]
    )
    assert pairs == 2


def test_gen05_fails_much_more_often(corrective: pd.DataFrame) -> None:
    mtbf = {
        asset: rows["day"].sort_values().diff().dt.days.mean()
        for asset, rows in corrective.groupby("asset_id")
        if len(rows) >= 2
    }
    assert mtbf["GEN-05"] < pd.Series(mtbf).median() / 2


def test_gen06_is_new_with_one_corrective(log: pd.DataFrame, corrective: pd.DataFrame) -> None:
    assert (corrective["asset_id"] == "GEN-06").sum() == 1
    assert (log[log["asset_id"] == "GEN-06"]["date"] >= "2026-09-01").all()


def test_winter_has_more_battery_and_starting_trouble(corrective: pd.DataFrame) -> None:
    winter = corrective["day"].dt.month.isin([12, 1, 2])
    share = corrective["symptom_id"].isin([1, 2, 12])
    assert share[winter].mean() > share[~winter].mean()


def test_database_matches_the_csv(log: pd.DataFrame) -> None:
    with closing(connect_incidents()) as connection:
        count = connection.execute("SELECT COUNT(*) FROM incidents").fetchone()[0]
        open_ids = connection.execute("SELECT wo_id FROM incidents WHERE resolved = 0").fetchall()
    assert count == len(log)
    assert [wo_id for (wo_id,) in open_ids] == list(log[log["resolved"] == "False"]["wo_id"])


def test_symptom_texts_are_hand_written_and_hide_the_cause(corrective: pd.DataFrame) -> None:
    titles = load_faults().groupby("symptom_id")["symptom"].first()
    stopwords = {"and", "for", "not", "the", "with", "from", "set"}
    for row in corrective.itertuples():
        text = row.symptom_text.lower()
        assert not text.startswith("operator reports:"), row.incident_id
        title_words = set(re.findall(r"[a-z]{3,}", titles[row.symptom_id].lower()))
        cause_words = set(re.findall(r"[a-z]{3,}", row.cause.lower())) - title_words - stopwords
        assert not any(re.search(rf"\b{word}", text) for word in cause_words), row.incident_id
