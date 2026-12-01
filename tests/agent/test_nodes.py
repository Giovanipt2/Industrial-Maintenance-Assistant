"""Tests of the agent nodes with a scripted LLM over the committed data (no Ollama).

Each test checks what the code does with the LLM's answer: keep it, correct it with
the fault table, or hand off.
"""

from collections.abc import Callable
from typing import Any

import pytest
from langchain_core.exceptions import OutputParserException
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from industrial_maintenance_assistant import config
from industrial_maintenance_assistant.agent import evidence as ev
from industrial_maintenance_assistant.agent import nodes
from industrial_maintenance_assistant.agent.nodes import (
    DiagnosisDecision,
    Hypothesis,
    IntakeDecision,
    PlanDecision,
    StepNote,
)
from industrial_maintenance_assistant.data_tools.tools import asset_stats, lookup_fault_table

REQUEST = "GEN-03 is overheating again, temperature light after 2 h under load"
LOW_COOLANT, LOOSE_BELT = 2, 5
COOLANT_WARNING = "WARNING: Cooling system operates at high temperatures."
OVERHEATING = lookup_fault_table(11)[0]["symptom"]
# The script_llm fixture: installs a FakeLLM (conftest.py) with the given replies.
ScriptLLM = Callable[..., Any]


def diagnosis_state(**extra: object) -> dict:
    """State of a GEN-03 overheating diagnosis after intake."""
    return {
        "request": REQUEST,
        "intent": "diagnosis",
        "asset_id": "GEN-03",
        "equipment": "MEP-803A",
        "symptom_id": 11,
        "symptom": OVERHEATING,
        "messages": [HumanMessage(REQUEST)],
        **extra,
    }


def tool_call(name: str, call_id: str, **args: object) -> dict:
    """A tool call as the LLM writes it."""
    return {"name": name, "args": args, "id": call_id, "type": "tool_call"}


def plan_of(*fault_steps: int) -> list[dict]:
    """A plan made of the given steps of symptom 11, as the planner builds it."""
    steps = {step["step"]: step for step in lookup_fault_table(11)}
    return [nodes._plan_step(rank, steps[n], "") for rank, n in enumerate(fault_steps, start=1)]


def prepared(plan: list[dict]) -> list[dict]:
    """Run the executor over every step of the plan, as the graph does."""
    state = diagnosis_state(plan=plan, current_step=0)
    while state["current_step"] < len(state["plan"]):
        state |= nodes.executor(state)
    return state["plan"]


def test_intake_keeps_a_listed_symptom_and_normalises_the_machine(
    script_llm: ScriptLLM, candidates: list[dict]
) -> None:
    llm = script_llm(
        IntakeDecision(
            intent="diagnosis", asset_id="generator 3", symptom_id=11, context="2 h under load"
        )
    )
    update = nodes.intake({"request": REQUEST})
    assert "escalation_reason" not in update
    assert (update["asset_id"], update["equipment"]) == ("GEN-03", "MEP-803A")
    assert (update["symptom_id"], update["symptom"]) == (11, OVERHEATING)
    assert update["context"] == "2 h under load" and update["llm_calls"] == 1
    assert f"- 11: {OVERHEATING}" in llm.prompts[0][0].content


@pytest.mark.parametrize(
    ("decision", "reason"),
    [
        (IntakeDecision(intent="diagnosis", asset_id="GEN-03", symptom_id=99), "Symptom not in"),
        (IntakeDecision(intent="diagnosis", asset_id="GEN-09", symptom_id=11), "'GEN-09'"),
        (IntakeDecision(intent="diagnosis", asset_id=None, symptom_id=11), "Insufficient"),
        (IntakeDecision(intent="other", asset_id=None, symptom_id=None), "Out of scope"),
    ],
)
def test_intake_hands_off(
    script_llm: ScriptLLM, candidates: list[dict], decision: IntakeDecision, reason: str
) -> None:
    script_llm(decision)
    assert reason in nodes.intake({"request": REQUEST})["escalation_reason"]


def test_intake_question_needs_no_symptom(script_llm: ScriptLLM, candidates: list[dict]) -> None:
    script_llm(IntakeDecision(intent="question", asset_id="GEN-03", symptom_id=None))
    update = nodes.intake({"request": "How many times has GEN-03 overheated?"})
    assert "escalation_reason" not in update
    assert update["symptom_id"] is None and update["intent"] == "question"


def test_structured_output_is_retried_once_with_the_error(
    script_llm: ScriptLLM, candidates: list[dict]
) -> None:
    llm = script_llm(
        OutputParserException("not JSON"),
        IntakeDecision(intent="diagnosis", asset_id="GEN-03", symptom_id=11),
    )
    update = nodes.intake({"request": REQUEST})
    assert update["llm_calls"] == 2 and update["symptom_id"] == 11
    assert "not JSON" in llm.prompts[1][-1].content


def test_intake_hands_off_after_two_invalid_outputs(
    script_llm: ScriptLLM, candidates: list[dict]
) -> None:
    script_llm(OutputParserException("not JSON"), OutputParserException("still not JSON"))
    update = nodes.intake({"request": REQUEST})
    assert update["llm_calls"] == 2
    assert update["escalation_reason"] == "Invalid structured output in intake"


def test_diagnose_agent_counts_tool_calls(script_llm: ScriptLLM) -> None:
    calls = [tool_call("asset_stats", "1", asset_id="GEN-03"), tool_call("query_incidents", "2")]
    script_llm(AIMessage("", tool_calls=calls))
    update = nodes.diagnose_agent(diagnosis_state(tool_calls_count=1))
    assert update["tool_calls_count"] == 3 and "escalation_reason" not in update


def test_diagnose_agent_stops_over_the_budget(script_llm: ScriptLLM) -> None:
    calls = [tool_call("asset_stats", "1", asset_id="GEN-03"), tool_call("query_incidents", "2")]
    script_llm(AIMessage("", tool_calls=calls))
    update = nodes.diagnose_agent(diagnosis_state(tool_calls_count=config.MAX_TOOL_CALLS - 1))
    assert f"more than {config.MAX_TOOL_CALLS} tool calls" in update["escalation_reason"]


def test_diagnose_agent_returns_the_answer_of_a_question(script_llm: ScriptLLM) -> None:
    script_llm(AIMessage("GEN-03 overheated 3 times."))
    update = nodes.diagnose_agent(diagnosis_state(intent="question"))
    assert update["messages"][0].content == "GEN-03 overheated 3 times."
    assert "hypotheses" not in update and update["llm_calls"] == 1


def test_diagnose_agent_checks_the_hypotheses_against_the_fault_table(
    script_llm: ScriptLLM,
) -> None:
    llm = script_llm(
        AIMessage("The fan belt of GEN-03 is loose (open WO-0115)."),
        DiagnosisDecision(
            hypotheses=[
                Hypothesis(step=99, confidence=0.9),
                Hypothesis(step=LOOSE_BELT, confidence=1.7, evidence=["open WO-0115"]),
                Hypothesis(step=LOOSE_BELT, confidence=0.2),
                Hypothesis(step=LOW_COOLANT, confidence=0.4),
                Hypothesis(step=1, confidence=0.1),
                Hypothesis(step=4, confidence=0.3),
            ],
            diagnosis_status="confirmed",
        ),
    )
    stats = ev.evidence_records("asset_stats", {"asset_id": "GEN-03"}, asset_stats("GEN-03"))
    update = nodes.diagnose_agent(diagnosis_state(evidence=stats))
    assert [h["step"] for h in update["hypotheses"]] == [LOOSE_BELT, LOW_COOLANT, 4]
    first = update["hypotheses"][0]
    assert (first["cause"], first["level"], first["confidence"]) == (
        "Loose fan belt",
        "next_higher",
        1.0,
    )
    assert update["diagnosis_status"] == "confirmed" and update["llm_calls"] == 2
    assert "Open incident WO-0115" in llm.prompts[1][-1].content


def test_diagnose_agent_hands_off_without_a_valid_hypothesis(script_llm: ScriptLLM) -> None:
    script_llm(
        AIMessage("No idea."),
        DiagnosisDecision(
            hypotheses=[Hypothesis(step=99, confidence=0.9)], diagnosis_status="uncertain"
        ),
    )
    update = nodes.diagnose_agent(diagnosis_state())
    assert update["escalation_reason"].startswith("No evidence")


def test_diagnose_tools_runs_the_calls_and_gives_errors_back() -> None:
    calls = [
        tool_call("lookup_fault_table", "1", symptom_id=11),
        tool_call("asset_stats", "2", asset_id="GEN-99"),
        tool_call("delete_everything", "3"),
    ]
    update = nodes.diagnose_tools({"messages": [AIMessage("", tool_calls=calls)]})
    answers = update["messages"]
    assert all(isinstance(answer, ToolMessage) for answer in answers)
    assert [answer.tool_call_id for answer in answers] == ["1", "2", "3"]
    assert answers[0].content.startswith("[{")
    assert answers[1].content.startswith("Error:") and "GEN-99" in answers[1].content
    assert "unknown tool delete_everything" in answers[2].content
    assert [record["source"] for record in update["evidence"]] == ["fault_table"] * 5
    assert [call["name"] for call in update["tool_log"]] == [
        "lookup_fault_table",
        "asset_stats",
        "delete_everything",
    ]


def test_planner_keeps_known_steps_and_reads_the_comment(script_llm: ScriptLLM) -> None:
    llm = script_llm(
        PlanDecision(
            order=[99, LOOSE_BELT, LOW_COOLANT, LOOSE_BELT],
            notes=[StepNote(step=LOW_COOLANT, note="Order antifreeze first.")],
            plan_notes="Belt first, then coolant.",
        )
    )
    hypotheses = [{"step": LOOSE_BELT, "cause": "Loose fan belt", "confidence": 0.8}]
    state = diagnosis_state(hypotheses=hypotheses, supervisor_comment="check stock first")
    update = nodes.planner(state)
    plan = update["plan"]
    assert [(step["step"], step["fault_step"]) for step in plan] == [(1, 5), (2, 2)]
    assert (plan[0]["wp"], plan[0]["page"], plan[0]["parts"]) == ("0009", 77, ["Fan belt"])
    assert plan[1]["note"] == "Order antifreeze first."
    assert update["plan_notes"] == "Belt first, then coolant."
    assert (update["current_step"], update["validation_errors"]) == (0, [])
    prompt = llm.prompts[0][0].content
    assert "check stock first" in prompt
    assert "Antifreeze (MIL-A-46153) out of stock (lead time 10 days)" in prompt


@pytest.mark.parametrize(
    "replies",
    [
        (PlanDecision(order=[42]),),
        (OutputParserException("bad"), OutputParserException("bad")),
    ],
)
def test_planner_falls_back_to_the_hypotheses_order(
    script_llm: ScriptLLM, replies: tuple[object, ...]
) -> None:
    script_llm(*replies)
    hypotheses = [{"step": LOOSE_BELT, "cause": "Loose fan belt", "confidence": 0.8}]
    update = nodes.planner(diagnosis_state(hypotheses=hypotheses))
    assert [step["fault_step"] for step in update["plan"]] == [5, 1, 2, 3, 4]


def test_executor_prepares_one_step_and_the_priority() -> None:
    state = diagnosis_state(plan=plan_of(LOW_COOLANT, LOOSE_BELT), current_step=0)
    update = nodes.executor(state)
    coolant = update["plan"][0]
    assert update["current_step"] == 1
    assert coolant["status"] == "awaiting part" and coolant["done_by"] == "operator"
    assert coolant["parts_status"][0]["in_stock"] is False
    assert any(w.startswith(COOLANT_WARNING) for w in coolant["safety_warnings"])
    assert (update["priority"], update["priority_reason"]) == ("high", "open incident WO-0115")
    assert update["estimated_mttr_h"] == 7.0
    update = nodes.executor(state | update)
    belt = update["plan"][1]
    assert belt["status"] == "ready"
    assert belt["done_by"] == "operator; corrective action: next higher maintenance level"
    assert belt["safety_warnings"] == [] and "priority" not in update


def test_validate_accepts_a_prepared_plan() -> None:
    update = nodes.validate(diagnosis_state(plan=prepared(plan_of(LOW_COOLANT, LOOSE_BELT))))
    assert update == {"validation_errors": [], "revision_count": 0}


def test_validate_finds_a_wrong_page_unchecked_parts_and_missing_warnings() -> None:
    plan = prepared(plan_of(LOW_COOLANT, LOOSE_BELT))
    plan[0] = plan[0] | {"page": 200, "safety_warnings": []}
    del plan[1]["parts_status"]
    errors = nodes.validate(diagnosis_state(plan=plan))["validation_errors"]
    assert errors == [
        "Step 1: WP 0009 p. 200 is not in the manual.",
        "Step 1: safety warnings of the manual missing.",
        "Step 2: parts not checked.",
    ]


def test_validate_hands_off_after_the_revision_limit() -> None:
    state = diagnosis_state(plan=[], revision_count=config.MAX_REVISIONS)
    update = nodes.validate(state)
    assert update["validation_errors"] == ["Empty plan: no step to carry out."]
    assert update["escalation_reason"].startswith(f"Plan invalid after {config.MAX_REVISIONS}")


def test_create_work_order_needs_an_approval() -> None:
    update = nodes.create_work_order(diagnosis_state(approval="reject"))
    assert update == {"escalation_reason": "Work order refused: the plan was not approved"}


def test_respond_uses_templates_without_a_work_order() -> None:
    handoff = nodes.respond(
        diagnosis_state(
            escalation_reason="No evidence",
            tool_log=[{"name": "asset_stats", "args": {"asset_id": "GEN-03"}}],
        )
    )
    assert "Reason: No evidence" in handoff["final_answer"]
    assert 'Checked: asset_stats({"asset_id": "GEN-03"})' in handoff["final_answer"]
    cancelled = nodes.respond(diagnosis_state(approval="cancel"))
    assert cancelled["final_answer"].startswith("Cancelled by the supervisor")
    assert "llm_calls" not in handoff and "llm_calls" not in cancelled


def test_respond_cites_the_sources_of_a_question() -> None:
    incidents = [
        {"incident_id": "INC-0126", "date": "2026-10-21", "cause": "Low coolant level"}
        | {"symptom_id": 11, "step": 2, "action": "Coolant topped up", "wo_id": "WO-0126"}
        | {"resolved": True, "asset_id": "GEN-03"}
    ]
    state = diagnosis_state(intent="question", messages=[AIMessage("3 times.")])
    state["evidence"] = [{"source": "incidents"} | incident for incident in incidents]
    answer = nodes.respond(state)["final_answer"]
    assert answer == "3 times.\n\nSources: INC-0126 (2026-10-21, Low coolant level)"


def test_respond_appends_the_plan_to_the_opening_of_the_llm(
    script_llm: ScriptLLM, approved_state: dict
) -> None:
    llm = script_llm(AIMessage("  The fan belt of GEN-03 is loose (open WO-0115).  "))
    update = nodes.respond(approved_state)
    opening, plan = update["final_answer"].split("\n\n", 1)
    assert opening == "The fan belt of GEN-03 is loose (open WO-0115)."
    assert plan.startswith("Work order WO-0130: priority high")
    assert update["llm_calls"] == 1
    system, user = llm.prompts[0]
    assert isinstance(user, HumanMessage) and user.content == approved_state["request"]
    assert "Step 1, done by: operator. Check coolant level." in system.content
