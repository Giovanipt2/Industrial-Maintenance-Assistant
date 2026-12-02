"""Final-answer texts written in code: approved plan, hand-off, question sources, cancellation.

respond (nodes.py) uses them so that what must be exact (the manual's actions, parts,
references, the work order) never depends on the LLM's wording; the LLM only writes the
opening of an approved diagnosis from the facts given by respond_facts.
"""

import json

from langchain_core.messages import AIMessage

from industrial_maintenance_assistant.agent import evidence as ev

MAX_SOURCES = 8
NO_TOOL_WARNING = "No tool was called: this answer is not based on the manual or the history."
# qwen3.8 sometimes writes a draft and "</think>" before its answer, even with reasoning off.
THINK_END = "</think>"


def visible_text(content: str) -> str:
    """The model's answer without a leaked draft: the text after the last "</think>"."""
    return content.rsplit(THINK_END, 1)[-1].strip()


def availability(part: dict) -> str:
    """Stock of one part in words (from check_parts), e.g. "Fan belt in stock"."""
    if part["in_stock"]:
        return f"{part['item']} in stock"
    return f"{part['item']} out of stock (lead time {part['lead_time_days']} days)"


def parts_text(step: dict) -> str:
    """Parts of a prepared plan step and their stock, in words."""
    return "; ".join(availability(part) for part in step.get("parts_status", [])) or "none"


def respond_facts(state: dict) -> str:
    """Facts of an approved diagnosis for the LLM's opening (RESPOND_PROMPT's format)."""
    hypotheses = [
        f"{rank}. {h['cause']} (confidence {h['confidence']}; evidence: "
        f"{', '.join(h.get('evidence', [])) or 'none'})"
        for rank, h in enumerate(state.get("hypotheses", []), start=1)
    ]
    steps = [
        f"Step {step['step']}, done by: {step.get('done_by')}. {step['test_or_inspection']} -> "
        f"{step['action']} Parts: {parts_text(step)}. Status: {step.get('status')}."
        + (f" Note: {step['note']}" if step.get("note") else "")
        for step in state.get("plan", [])
    ]
    return "\n".join(
        [
            f"Machine: {state.get('asset_id')}. Malfunction: {state.get('symptom')}",
            f"Hypotheses: {'; '.join(hypotheses) or 'none'}",
            "Plan:",
            *steps,
            f"Supervisor's comment: {state.get('supervisor_comment') or 'none'}",
            f"Planner's notes: {state.get('plan_notes') or 'none'}",
        ]
    )


def plan_text(state: dict) -> str:
    """The work order and its approved plan, with the manual's exact wording and warnings."""
    mttr = state.get("estimated_mttr_h")
    duration = f"{mttr} h" if mttr is not None else "unknown"
    lines = [
        f"Work order {state.get('work_order_id')}: priority {state.get('priority')} "
        f"({state.get('priority_reason')}), estimated duration {duration}, approved by "
        f"{state.get('approver') or 'n/a'}.",
        "",
        "Approved plan:",
    ]
    for step in state.get("plan", []):
        lines += [
            f"{step['step']}. {step['test_or_inspection']} {step['action']}",
            f"   Done by: {step.get('done_by')}. Parts: {parts_text(step)}. "
            f"Status: {step.get('status')}. Manual: WP {step['wp']} p. {step['page']}, "
            f"fault table step {step['fault_step']}.",
            *(f"   {warning}" for warning in step.get("safety_warnings", [])),
        ]
        if step.get("note"):
            lines.append(f"   Note: {step['note']}")
    return "\n".join(lines)


def checked_calls(state: dict) -> str:
    """The tool calls of the run, e.g. 'asset_stats({"asset_id": "GEN-03"})'."""
    return ", ".join(
        f"{call['name']}({json.dumps(call['args'])})" for call in state.get("tool_log", [])
    )


def handoff_answer(state: dict) -> str:
    """Answer of a hand-off: the reason and what was checked."""
    return "\n".join(
        [
            "Escalated to an expert: no work order was created.",
            f"Machine: {state.get('asset_id') or 'unknown'}",
            f"Request: {state.get('request')}",
            f"Reason: {state.get('escalation_reason')}",
            f"Checked: {checked_calls(state) or 'nothing (stopped at intake)'}",
        ]
    )


def question_answer(state: dict) -> str:
    """The LLM's answer to a question, then its sources, or a warning when it has none."""
    last = state["messages"][-1]
    answer = visible_text(last.content) if isinstance(last, AIMessage) else ""
    cited = ev.sources(state.get("evidence", []))[:MAX_SOURCES]
    if cited:
        return f"{answer}\n\nSources: {'; '.join(cited)}"
    if state.get("tool_log"):
        return f"{answer}\n\nChecked, no source found: {checked_calls(state)}"
    return f"{answer}\n\n{NO_TOOL_WARNING}"


def cancelled_answer(state: dict) -> str:
    """Answer of a run cancelled by the supervisor."""
    return (
        f"Cancelled by the supervisor: no work order was created for {state.get('asset_id')} "
        f"({state.get('symptom')})."
    )
