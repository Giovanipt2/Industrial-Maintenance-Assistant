"""Fixtures of the agent tests: an approved GEN-03 state prepared by the executor.

The scripted LLM, the fixed symptom candidates and the temporary runtime files are
shared with the app tests, in tests/conftest.py.
"""

import pytest

from industrial_maintenance_assistant.agent import nodes
from industrial_maintenance_assistant.data_tools.tools import lookup_fault_table

OVERHEATING = "COOLANT TEMPERATURE indicator indicates engine overheating."


@pytest.fixture
def approved_state() -> dict:
    """GEN-03 overheating, approved: coolant check (awaiting antifreeze), then the fan belt."""
    steps = {step["step"]: step for step in lookup_fault_table(11)}
    plan = [nodes._plan_step(rank, steps[n], "") for rank, n in enumerate((2, 5), start=1)]
    state = {
        "request": "GEN-03 is overheating again",
        "intent": "diagnosis",
        "asset_id": "GEN-03",
        "symptom_id": 11,
        "symptom": OVERHEATING,
        "hypotheses": [
            {"step": 5, "cause": "Loose fan belt", "confidence": 0.8, "evidence": ["open WO-0115"]}
        ],
        "plan": plan,
        "current_step": 0,
    }
    while state["current_step"] < len(plan):
        state |= nodes.executor(state)
    return state | {"approval": "approve", "approver": "M. Dupont", "work_order_id": "WO-0130"}
