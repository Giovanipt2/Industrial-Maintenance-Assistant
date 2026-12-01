"""Integrity tests of the hand-checked data files: faults.csv, assets.csv, inventory.csv."""

from pathlib import Path

import pandas as pd
import pytest

from industrial_maintenance_assistant import config

FAULT_COLUMNS = [
    "symptom_id",
    "system",
    "symptom",
    "step",
    "test_or_inspection",
    "corrective_action",
    "cause",
    "action_taken",
    "parts",
    "level",
    "wp",
    "page",
]
OPTIONAL_FAULT_COLUMNS = {"parts"}
LEVELS = {"operator", "next_higher"}
WP_0009_PAGES = range(71, 82)
MAX_CAUSE_WORDS = 6
MAX_ACTION_WORDS = 10
PART_SEPARATOR = "; "


def _read(path: Path) -> pd.DataFrame:
    """Read a CSV as text, keeping empty cells as "" and codes such as "0009" intact."""
    return pd.read_csv(path, dtype=str, keep_default_na=False)


@pytest.fixture(scope="module")
def faults() -> pd.DataFrame:
    """The fault table, with symptom_id, step and page as integers."""
    table = _read(config.FAULTS_CSV)
    return table.astype({"symptom_id": int, "step": int, "page": int})


@pytest.fixture(scope="module")
def inventory() -> pd.DataFrame:
    """The parts inventory, with quantity as an integer."""
    return _read(config.INVENTORY_CSV).astype({"quantity": int, "lead_time_days": int})


def test_faults_columns_in_order(faults: pd.DataFrame) -> None:
    assert list(faults.columns) == FAULT_COLUMNS


def test_faults_cover_19_symptoms(faults: pd.DataFrame) -> None:
    assert set(faults["symptom_id"]) == set(range(1, 20))


def test_fault_steps_are_consecutive_from_1(faults: pd.DataFrame) -> None:
    for symptom_id, steps in faults.groupby("symptom_id")["step"]:
        assert list(steps) == list(range(1, len(steps) + 1)), f"symptom {symptom_id}"
    assert not faults.duplicated(["symptom_id", "step"]).any()


def test_required_fault_columns_are_filled(faults: pd.DataFrame) -> None:
    required = [column for column in FAULT_COLUMNS if column not in OPTIONAL_FAULT_COLUMNS]
    for column in required:
        assert (faults[column].astype(str).str.strip() != "").all(), column


def test_faults_come_from_wp_0009(faults: pd.DataFrame) -> None:
    assert (faults["wp"] == "0009").all()
    assert faults["page"].isin(WP_0009_PAGES).all()
    assert set(faults["level"]) <= LEVELS


def test_cause_and_action_are_short(faults: pd.DataFrame) -> None:
    assert (faults["cause"].str.split().str.len() <= MAX_CAUSE_WORDS).all()
    assert (faults["action_taken"].str.split().str.len() <= MAX_ACTION_WORDS).all()


def test_fault_parts_exist_in_inventory(faults: pd.DataFrame, inventory: pd.DataFrame) -> None:
    items = set(inventory["item"])
    used = {part for parts in faults["parts"] if parts for part in parts.split(PART_SEPARATOR)}
    assert used <= items, used - items


def test_assets_are_gen_01_to_06() -> None:
    assets = _read(config.ASSETS_CSV)
    assert list(assets["asset_id"]) == [f"GEN-{n:02d}" for n in range(1, 7)]


def test_inventory_items_unique_and_antifreeze_out_of_stock(inventory: pd.DataFrame) -> None:
    assert inventory["item"].is_unique
    antifreeze = inventory[inventory["item"].str.startswith("Antifreeze")]
    assert list(antifreeze["quantity"]) == [0]
