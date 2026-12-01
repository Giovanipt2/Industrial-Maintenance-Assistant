"""Tests of the work orders: priority rule, numbering, Markdown file and runtime table."""

import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from industrial_maintenance_assistant import config
from industrial_maintenance_assistant.agent.work_orders import (
    next_wo_id,
    priority_for,
    save_work_order,
)
from industrial_maintenance_assistant.data_tools.tools import asset_stats


@pytest.fixture
def runtime(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Send the work-order files and table to a temporary directory."""
    monkeypatch.setattr(config, "WORK_ORDERS_DIR", tmp_path / "work_orders")
    monkeypatch.setattr(config, "WORK_ORDERS_DB", tmp_path / "runtime" / "work_orders.db")
    return tmp_path


def test_priority_high_for_an_open_incident() -> None:
    assert priority_for(asset_stats("GEN-03")) == ("high", "open incident WO-0115")


def test_priority_high_for_a_low_mtbf() -> None:
    priority, reason = priority_for(asset_stats("GEN-05"))
    assert priority == "high" and reason.startswith("MTBF 20.2 days")


def test_priority_normal_otherwise() -> None:
    assert priority_for(asset_stats("GEN-01"))[0] == "normal"


def test_numbering_continues_after_the_incident_log(runtime: Path) -> None:
    assert next_wo_id() == "WO-0130"


def test_save_work_order_writes_the_file_and_the_row(runtime: Path) -> None:
    state = {
        "asset_id": "GEN-03",
        "symptom_id": 11,
        "symptom": "COOLANT TEMPERATURE indicator indicates engine overheating.",
        "priority": "high",
        "priority_reason": "open incident WO-0115",
        "approver": "supervisor",
        "hypotheses": [{"step": 5, "cause": "Loose fan belt", "confidence": 0.8, "evidence": []}],
        "plan": [
            {
                "step": 1,
                "action": "If loose, notify next higher maintenance level.",
                "done_by": "next higher maintenance level",
                "parts": ["Fan belt"],
                "status": "ready",
                "wp": "0009",
                "page": 77,
                "safety_warnings": ["WARNING: Cooling system operates at high temperatures."],
            }
        ],
    }
    assert save_work_order(state) == "WO-0130"
    markdown = (config.WORK_ORDERS_DIR / "WO-0130.md").read_text(encoding="utf-8")
    assert "# Work order WO-0130" in markdown
    assert "| Priority | high: open incident WO-0115 |" in markdown
    assert "WARNING: Cooling system operates at high temperatures." in markdown
    with closing(sqlite3.connect(config.WORK_ORDERS_DB)) as connection:
        rows = connection.execute(
            "SELECT wo_id, asset_id, priority, status FROM work_orders"
        ).fetchall()
    assert rows == [("WO-0130", "GEN-03", "high", "open")]
    assert next_wo_id() == "WO-0131"
