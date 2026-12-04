"""The demo scenario (docs/PROJECT_DEFINITION.md §12) end to end with the real chat model.

It needs Ollama, the search index and the model of config.LLM_MODEL. It checks the
structure of the run (route, ranking, plan, stock, work order), not the model's wording.
"""

from collections.abc import Iterator
from pathlib import Path

import pytest

from industrial_maintenance_assistant.agent import api

DEMO_REQUEST = "GEN-03 is overheating again, temperature light after 2 h under load"
COOLANT_FIRST = "Do the coolant check first, the operator can do it now."
SUPERVISOR = "M. Dupont"
COOLANT_STEP = 2


def last(events: Iterator[dict]) -> dict:
    """Consume a stream of events and return the last one (interrupt or end)."""
    return list(events)[-1]


@pytest.mark.ollama
def test_demo_ranks_the_fan_belt_follows_the_comment_and_writes_the_work_order(
    runtime: Path, search_index: None
) -> None:
    pause = last(api.start_run(DEMO_REQUEST, "demo"))
    assert pause["node"] == api.APPROVAL_NODE
    question = pause["interrupt_value"]
    assert question["hypotheses"][0]["cause"] == "Loose fan belt"
    assert question["priority"] == "high" and question["validation_errors"] == []

    rejection = {"decision": "reject", "comment": COOLANT_FIRST, "approver": SUPERVISOR}
    first_step = last(api.resume_run("demo", rejection))["interrupt_value"]["plan"][0]
    assert first_step["fault_step"] == COOLANT_STEP and first_step["status"] == "awaiting part"

    assert last(api.resume_run("demo", {"decision": "approve", "approver": SUPERVISOR}))["done"]
    result = api.get_result("demo")
    assert result["status"] == "completed" and result["work_order_id"] == "WO-0130"
    assert (runtime / "work_orders" / "WO-0130.md").is_file()
    assert "\n\nWork order WO-0130: priority high" in result["final_answer"]
    assert "</think>" not in result["final_answer"]
