"""Fixtures of the app tests: the scripted LLM replies of a GEN-03 overheating diagnosis."""

import pytest
from langchain_core.messages import AIMessage

from industrial_maintenance_assistant.agent.nodes import (
    DiagnosisDecision,
    Hypothesis,
    IntakeDecision,
    PlanDecision,
)


def tool_call(name: str, call_id: str, **args: object) -> dict:
    """A tool call as the LLM writes it."""
    return {"name": name, "args": args, "id": call_id, "type": "tool_call"}


@pytest.fixture
def diagnosis_replies() -> list[object]:
    """LLM replies of the demo diagnosis, up to the first plan (belt first, then coolant)."""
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
