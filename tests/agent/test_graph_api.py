"""Tests of the graph routing, the node timer and the run status of the public API."""

from pathlib import Path

import pytest
from langchain_core.messages import AIMessage

from industrial_maintenance_assistant import config
from industrial_maintenance_assistant.agent import api
from industrial_maintenance_assistant.agent.graph import (
    _timed,
    route_approval,
    route_diagnose,
    route_executor,
    route_intake,
    route_validate,
)

TOOL_CALL = AIMessage("", tool_calls=[{"name": "asset_stats", "args": {}, "id": "1"}])


def test_route_intake() -> None:
    assert route_intake({"escalation_reason": "no machine"}) == "handoff_to_expert"
    assert route_intake({}) == "diagnose_agent"


@pytest.mark.parametrize(
    ("state", "expected"),
    [
        ({"escalation_reason": "limit", "messages": [TOOL_CALL]}, "handoff_to_expert"),
        ({"messages": [TOOL_CALL]}, "diagnose_tools"),
        ({"intent": "question", "messages": [AIMessage("3 times")]}, "respond"),
        ({"intent": "diagnosis", "messages": [AIMessage("done")]}, "planner"),
    ],
)
def test_route_diagnose(state: dict, expected: str) -> None:
    assert route_diagnose(state) == expected


def test_route_executor() -> None:
    assert route_executor({"plan": [{}, {}], "current_step": 1}) == "executor"
    assert route_executor({"plan": [{}, {}], "current_step": 2}) == "validate"


@pytest.mark.parametrize(
    ("state", "expected"),
    [
        ({"escalation_reason": "max revisions"}, "handoff_to_expert"),
        ({"validation_errors": ["bad page"]}, "planner"),
        ({"validation_errors": ["bad page"], "approval": "edit"}, "human_approval"),
        ({"validation_errors": []}, "human_approval"),
    ],
)
def test_route_validate(state: dict, expected: str) -> None:
    assert route_validate(state) == expected


@pytest.mark.parametrize(
    ("approval", "expected"),
    [
        ("approve", "create_work_order"),
        ("edit", "executor"),
        ("reject", "planner"),
        ("cancel", "respond"),
    ],
)
def test_route_approval(approval: str, expected: str) -> None:
    assert route_approval({"approval": approval}) == expected
    assert route_approval({"approval": approval, "escalation_reason": "x"}) == "handoff_to_expert"


def test_timed_adds_the_run_time() -> None:
    update = _timed(lambda state: {"plan": []})({})
    assert update["plan"] == [] and update["elapsed_s"] >= 0


@pytest.mark.parametrize(
    ("values", "next_node", "expected"),
    [
        ({"plan": [1]}, "human_approval", "waiting_approval"),
        ({}, "planner", "running"),
        ({"final_answer": "x", "escalation_reason": "no evidence"}, None, "escalated"),
        ({"final_answer": "x", "work_order_id": "WO-0130"}, None, "completed"),
        ({"final_answer": "x", "intent": "question"}, None, "answered"),
        ({"final_answer": "x", "approval": "cancel"}, None, "cancelled"),
    ],
)
def test_run_status(values: dict, next_node: str | None, expected: str) -> None:
    assert api.run_status(values, next_node) == expected


def test_get_result_of_an_unknown_thread(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(config, "CHECKPOINT_DB", tmp_path / "checkpoints.db")
    api.get_graph.cache_clear()
    try:
        assert api.get_result("no-such-thread") == {"status": "not_found"}
    finally:
        api.get_graph.cache_clear()


def test_stream_updates_are_json_safe() -> None:
    update = api._serializable({"messages": [TOOL_CALL], "plan": [{"step": 1}]})
    assert update["messages"][0]["tool_calls"][0]["name"] == "asset_stats"
    assert update["plan"] == [{"step": 1}]
