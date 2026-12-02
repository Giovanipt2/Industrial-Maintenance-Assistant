"""Tests of the final-answer texts written in code (answers.py)."""

from langchain_core.messages import AIMessage

from industrial_maintenance_assistant.agent import answers

NEXT_HIGHER = "operator; corrective action: next higher maintenance level"


def test_plan_text_keeps_the_manual_wording_stock_and_warnings(approved_state: dict) -> None:
    lines = answers.plan_text(approved_state).splitlines()
    assert lines[0] == (
        "Work order WO-0130: priority high (open incident WO-0115), estimated duration 7.0 h, "
        "approved by M. Dupont."
    )
    assert lines[3] == (
        "1. Check coolant level. If low, add coolant, refer to WP 0015, Servicing. "
        "If full, go to Step 3."
    )
    assert lines[4] == (
        "   Done by: operator. Parts: Antifreeze (MIL-A-46153) out of stock (lead time 10 days). "
        "Status: awaiting part. Manual: WP 0009 p. 77, fault table step 2."
    )
    assert lines[5].startswith("   WARNING: Cooling system operates at high temperatures.")
    assert "2. Check for loose fan belt. If loose, notify next higher maintenance level." in lines
    assert f"   Done by: {NEXT_HIGHER}. Parts: Fan belt in stock." in "\n".join(lines)


def test_respond_facts_give_the_status_and_who_does_each_step(approved_state: dict) -> None:
    facts = answers.respond_facts(approved_state)
    assert "Hypotheses: 1. Loose fan belt (confidence 0.8; evidence: open WO-0115)" in facts
    assert "Status: awaiting part." in facts
    assert f"Step 2, done by: {NEXT_HIGHER}. Check for loose fan belt." in facts
    assert facts.endswith("Supervisor's comment: none\nPlanner's notes: none")


def test_question_answer_without_a_tool_call_carries_a_warning() -> None:
    state = {"messages": [AIMessage("About 3 times.")]}
    assert answers.question_answer(state) == f"About 3 times.\n\n{answers.NO_TOOL_WARNING}"


def test_question_answer_lists_the_calls_that_found_nothing() -> None:
    call = {"name": "query_incidents", "args": {"asset_id": "GEN-06"}}
    state = {"messages": [AIMessage("No incident found.")], "tool_log": [call]}
    assert answers.question_answer(state).endswith(
        'Checked, no source found: query_incidents({"asset_id": "GEN-06"})'
    )


def test_visible_text_drops_a_leaked_draft() -> None:
    leaked = "GEN-03 overheated 3 times (draft).\n</think>\n\nGEN-03 overheated 3 times."
    assert answers.visible_text(leaked) == "GEN-03 overheated 3 times."
    assert answers.visible_text("  No draft here.\n") == "No draft here."
