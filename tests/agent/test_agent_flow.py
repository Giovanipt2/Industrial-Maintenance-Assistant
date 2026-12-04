"""End-to-end runs of the compiled graph through the public API, with a scripted LLM.

They follow the routes of docs/PROJECT_DEFINITION.md §5.1: diagnosis with reject then approve,
an invalid edit sent back to the supervisor, a question answered, a hand-off at intake.
"""

import sqlite3
from collections.abc import Callable
from contextlib import closing
from pathlib import Path
from typing import Any

from langchain_core.messages import AIMessage

from industrial_maintenance_assistant import config
from industrial_maintenance_assistant.agent import api
from industrial_maintenance_assistant.agent.nodes import (
    DiagnosisDecision,
    Hypothesis,
    IntakeDecision,
    PlanDecision,
)

REQUEST = "GEN-03 is overheating again, temperature light after 2 h under load"
SUPERVISOR = "M. Dupont"
# The script_llm fixture: installs a FakeLLM (conftest.py) with the given replies.
ScriptLLM = Callable[..., Any]


def tool_call(name: str, call_id: str, **args: object) -> dict:
    """A tool call as the LLM writes it."""
    return {"name": name, "args": args, "id": call_id, "type": "tool_call"}


def diagnosis_until_first_plan() -> list[object]:
    """LLM replies of a GEN-03 overheating diagnosis, up to the first plan."""
    return [
        IntakeDecision(intent="diagnosis", asset_id="GEN-03", symptom_id=11, context="2 h load"),
        AIMessage(
            "",
            tool_calls=[
                tool_call("lookup_fault_table", "1", symptom_id=11),
                tool_call("asset_stats", "2", asset_id="GEN-03"),
                tool_call("query_incidents", "3", asset_id="GEN-03"),
            ],
        ),
        AIMessage("Open WO-0115: loose fan belt. Coolant was topped up 3 times."),
        DiagnosisDecision(
            hypotheses=[
                Hypothesis(step=5, confidence=0.8, evidence=["open WO-0115"]),
                Hypothesis(step=2, confidence=0.3, evidence=["INC-0126"]),
            ],
            diagnosis_status="confirmed",
        ),
        PlanDecision(order=[5, 2], plan_notes="Belt first: open WO-0115."),
    ]


def run(events: object) -> dict:
    """Consume a stream of events and return the last one (interrupt or end)."""
    return list(events)[-1]


def test_diagnosis_reject_then_approve_writes_the_work_order(
    script_llm: ScriptLLM, candidates: list[dict], runtime: Path
) -> None:
    llm = script_llm(
        *diagnosis_until_first_plan(),
        PlanDecision(order=[2, 5], plan_notes="Antifreeze stock checked first, as asked."),
        AIMessage("WO-0130 written for GEN-03: loose fan belt."),
    )
    pause = run(api.start_run(REQUEST, "demo"))
    assert pause["node"] == "human_approval"
    question = pause["interrupt_value"]
    assert [step["fault_step"] for step in question["plan"]] == [5, 2]
    assert question["priority"] == "high" and question["validation_errors"] == []
    assert api.get_result("demo")["status"] == "waiting_approval"

    rejection = {"decision": "reject", "comment": "check stock first", "approver": SUPERVISOR}
    pause = run(api.resume_run("demo", rejection))
    assert [step["fault_step"] for step in pause["interrupt_value"]["plan"]] == [2, 5]
    assert "check stock first" in llm.prompts[-1][0].content

    end = run(api.resume_run("demo", {"decision": "approve", "approver": SUPERVISOR}))
    assert end == {"node": "end", "update": {}, "done": True}
    result = api.get_result("demo")
    assert result["status"] == "completed" and result["work_order_id"] == "WO-0130"
    opening, plan = result["final_answer"].split("\n\n", 1)
    assert opening == "WO-0130 written for GEN-03: loose fan belt."
    assert plan.startswith("Work order WO-0130: priority high")
    assert [call["name"] for call in result["tool_calls"]] == [
        "lookup_fault_table",
        "asset_stats",
        "query_incidents",
    ]
    assert result["llm_calls"] == 7 and llm.replies == []
    assert result["plan"][0]["status"] == "awaiting part"
    assert (runtime / "work_orders" / "WO-0130.md").is_file()
    with closing(sqlite3.connect(config.WORK_ORDERS_DB)) as connection:
        rows = connection.execute("SELECT wo_id, approver, priority FROM work_orders").fetchall()
    assert rows == [("WO-0130", SUPERVISOR, "high")]


def test_an_invalid_edit_goes_back_to_the_supervisor(
    script_llm: ScriptLLM, candidates: list[dict], runtime: Path
) -> None:
    script_llm(*diagnosis_until_first_plan())
    plan = run(api.start_run(REQUEST, "edit"))["interrupt_value"]["plan"]
    edits = [step | {"page": 200} for step in plan]
    pause = run(api.resume_run("edit", {"decision": "edit", "edits": edits}))
    assert pause["node"] == "human_approval"
    question = pause["interrupt_value"]
    assert [step["page"] for step in question["plan"]] == [200, 200]
    assert question["validation_errors"][0] == "Step 1: WP 0009 p. 200 is not in the manual."

    run(api.resume_run("edit", {"decision": "postpone"}))
    result = api.get_result("edit")
    assert result["status"] == "cancelled" and result["approval"] == "cancel"
    assert result["work_order_id"] is None and not (runtime / "work_orders").exists()


def test_a_question_is_answered_with_its_sources(
    script_llm: ScriptLLM, candidates: list[dict], runtime: Path
) -> None:
    script_llm(
        IntakeDecision(intent="question", asset_id="GEN-03", symptom_id=11),
        AIMessage(
            "",
            tool_calls=[
                tool_call(
                    "query_incidents", "1", asset_id="GEN-03", symptom_id=11, since="2026-06-03"
                )
            ],
        ),
        AIMessage("GEN-03 overheated 3 times in the last 180 days."),
    )
    run(api.start_run("How many times has GEN-03 overheated in the last 180 days?", "ask"))
    result = api.get_result("ask")
    assert result["status"] == "answered" and result["llm_calls"] == 3
    assert result["final_answer"].startswith("GEN-03 overheated 3 times")
    assert "INC-0126 (2026-10-21, Low coolant level)" in result["final_answer"]
    assert result["plan"] == [] and result["work_order_id"] is None


def test_an_unknown_machine_is_handed_off_at_intake(
    script_llm: ScriptLLM, candidates: list[dict], runtime: Path
) -> None:
    script_llm(IntakeDecision(intent="diagnosis", asset_id="GEN-09", symptom_id=11))
    run(api.start_run("GEN-09 is overheating", "unknown"))
    result = api.get_result("unknown")
    assert result["status"] == "escalated" and result["llm_calls"] == 1
    assert result["escalation_reason"].startswith("Insufficient information")
    assert "Checked: nothing (stopped at intake)" in result["final_answer"]
    assert result["tool_calls"] == [] and result["elapsed_s"] >= 0
