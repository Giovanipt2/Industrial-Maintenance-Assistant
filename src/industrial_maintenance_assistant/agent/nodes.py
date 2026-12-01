"""The 10 nodes of the agent graph (Project_Definition §5.1).

LLM nodes: intake, diagnose_agent, planner and respond. Code nodes: diagnose_tools,
executor, validate, human_approval, create_work_order and handoff_to_expert. Every
answer of the LLM is checked in code before it changes the state.
"""

import json
import re
from functools import lru_cache
from typing import Literal

from langchain_core.exceptions import OutputParserException
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.tools import ToolException
from langchain_ollama import ChatOllama
from langgraph.types import interrupt
from pydantic import BaseModel, Field, ValidationError

from industrial_maintenance_assistant import config
from industrial_maintenance_assistant.agent import evidence as ev
from industrial_maintenance_assistant.agent.prompts import (
    ANSWER_PROMPT,
    DIAGNOSE_PROMPT,
    HYPOTHESES_PROMPT,
    INTAKE_PROMPT,
    PLANNER_PROMPT,
    RESPOND_PROMPT,
)
from industrial_maintenance_assistant.agent.state import AgentState
from industrial_maintenance_assistant.agent.tools import (
    DIAGNOSE_TOOLS,
    TOOLS_BY_NAME,
    compact_result,
)
from industrial_maintenance_assistant.agent.work_orders import priority_for, save_work_order
from industrial_maintenance_assistant.data_tools.tools import (
    asset_stats,
    check_parts,
    get_asset,
    lookup_fault_table,
    match_symptom,
)
from industrial_maintenance_assistant.knowledge.index import load_chunks
from industrial_maintenance_assistant.knowledge.search import manual_warnings

DECISIONS = ("approve", "edit", "reject", "cancel")
NEXT_HIGHER, OPERATOR = "next_higher", "operator"
DONE_BY = {OPERATOR: "operator", NEXT_HIGHER: "next higher maintenance level"}
AWAITING_PART, READY = "awaiting part", "ready"
MAX_SOURCES = 8
_WP_REFERENCE = re.compile(r"WP (\d{4})")
# Errors of a tool's input or of a structured answer: given back to the LLM, not raised.
_TOOL_INPUT_ERRORS = (ValueError, ValidationError, ToolException)
_STRUCTURED_ERRORS = (OutputParserException, ValidationError, ValueError)


class IntakeDecision(BaseModel):
    """What the intake LLM reads in the technician's request."""

    intent: Literal["diagnosis", "question", "other"]
    asset_id: str | None = Field(description="Machine as written in the request, or null.")
    symptom_id: int | None = Field(description="Id of one candidate malfunction, or null.")
    context: str = Field(default="", description="Extra details given by the technician.")


class Hypothesis(BaseModel):
    """One possible cause: a step of the fault table, with its evidence."""

    step: int
    confidence: float
    evidence: list[str] = Field(default_factory=list)


class DiagnosisDecision(BaseModel):
    """The diagnosis: hypotheses, most likely first."""

    hypotheses: list[Hypothesis]
    diagnosis_status: Literal["confirmed", "uncertain"]


class StepNote(BaseModel):
    """A short note for one fault-table step of the plan."""

    step: int
    note: str


class PlanDecision(BaseModel):
    """The planner's choice: which fault-table steps, in which order, and why."""

    order: list[int]
    notes: list[StepNote] = Field(default_factory=list)
    plan_notes: str = ""


@lru_cache(maxsize=1)
def get_llm() -> ChatOllama:
    """Return the chat model, created once (lru_cache); built-in reasoning stays off."""
    return ChatOllama(
        model=config.LLM_MODEL,
        base_url=config.OLLAMA_BASE_URL,
        temperature=config.OLLAMA_TEMPERATURE,
        num_ctx=config.OLLAMA_NUM_CTX,
        reasoning=config.LLM_REASONING,
    )


def intake(state: AgentState) -> dict:
    """Read the request: intent, machine, malfunction (one of match_symptom's top 3), context.

    A diagnosis needs a known machine and a malfunction of the manual; otherwise, or for
    an out-of-scope request, the run is handed off.
    """
    request = state.get("request") or ""
    if not request:
        # LangGraph Studio sends messages directly, not via "request" key
        for message in reversed(state.get("messages", [])):
            if isinstance(message, HumanMessage):
                request = message.content
                break
    candidates = match_symptom(request)
    listed = "\n".join(
        f"- {c['symptom_id']}: {c['symptom']} (similarity {c['similarity']})" for c in candidates
    )
    messages = [
        SystemMessage(INTAKE_PROMPT.format(candidates=listed or "none")),
        HumanMessage(request),
    ]
    decision, calls = _structured(IntakeDecision, messages)
    update = {"candidates": candidates, "tool_calls_count": 0, "llm_calls": calls}
    if decision is None:
        return {**update, "escalation_reason": "Invalid structured output in intake"}
    asset = get_asset(decision.asset_id) if decision.asset_id else None
    titles = {c["symptom_id"]: c["symptom"] for c in candidates}
    symptom_id = decision.symptom_id if decision.symptom_id in titles else None
    update |= {
        "intent": decision.intent,
        "asset_id": asset["asset_id"] if asset else None,
        "equipment": asset["model"] if asset else None,
        "symptom_id": symptom_id,
        "symptom": titles.get(symptom_id, request),
        "context": decision.context,
    }
    reason = _intake_problem(decision, asset, symptom_id)
    return {**update, "escalation_reason": reason} if reason else update


def diagnose_agent(state: AgentState) -> dict:
    """ReAct step: ask the LLM for tool calls or a conclusion, within the tool-call budget.

    For a diagnosis, the conclusion becomes up to MAX_HYPOTHESES hypotheses, checked
    against the fault table; for a question, the LLM's last message is the answer.
    """
    response = (
        get_llm()
        .bind_tools(DIAGNOSE_TOOLS)
        .invoke([SystemMessage(_investigation_prompt(state)), *state["messages"]])
    )
    update = {"messages": [response], "llm_calls": 1}
    if response.tool_calls:
        total = state.get("tool_calls_count", 0) + len(response.tool_calls)
        if total > config.MAX_TOOL_CALLS:
            reason = f"Diagnosis loop: more than {config.MAX_TOOL_CALLS} tool calls needed"
            return {**update, "escalation_reason": reason}
        return {**update, "tool_calls_count": total}
    if state.get("intent") == "question":
        return update
    conclusion = _hypotheses(state, [*state["messages"], response])
    return {**update, **conclusion, "llm_calls": 1 + conclusion["llm_calls"]}


def diagnose_tools(state: AgentState) -> dict:
    """Run the tool calls of the last LLM message; record the results as evidence.

    A tool error caused by its input (unknown machine, bad date...) goes back to the LLM
    as the tool's answer; a missing index (FileNotFoundError) stops the run.
    """
    message = state["messages"][-1]
    results: list[BaseMessage] = []
    records: list[dict] = []
    for call in message.tool_calls:
        tool = TOOLS_BY_NAME.get(call["name"])
        if tool is None:
            content = f"Error: unknown tool {call['name']}. Available: {sorted(TOOLS_BY_NAME)}."
            results.append(ToolMessage(content, tool_call_id=call["id"]))
            continue
        try:
            result = tool.invoke(call["args"])
        except _TOOL_INPUT_ERRORS as error:
            results.append(ToolMessage(f"Error: {error}", tool_call_id=call["id"]))
            continue
        results.append(ToolMessage(compact_result(result), tool_call_id=call["id"]))
        records += ev.evidence_records(call["name"], call["args"], result)
    log = [{"name": call["name"], "args": call["args"]} for call in message.tool_calls]
    return {"messages": results, "evidence": records, "tool_log": log}


def planner(state: AgentState) -> dict:
    """Build the candidate steps from the fault table; the LLM orders, selects and annotates.

    The LLM never writes a manual reference or a part: unknown or repeated step numbers
    are dropped, and the order of the hypotheses is used if its answer is unusable.
    """
    steps = {step["step"]: step for step in lookup_fault_table(state["symptom_id"])}
    messages = [SystemMessage(_planner_prompt(state, steps)), HumanMessage("Write the plan.")]
    decision, calls = _structured(PlanDecision, messages)
    order = _valid_order(decision.order if decision else [], steps)
    order = order or _hypothesis_order(state, steps)
    notes = {note.step: note.note for note in decision.notes} if decision else {}
    plan = [
        _plan_step(rank, steps[number], notes.get(number, ""))
        for rank, number in enumerate(order, start=1)
    ]
    plan_notes = decision.plan_notes if decision else "Default order: most likely cause first."
    return {
        "plan": plan,
        "plan_notes": plan_notes,
        "current_step": 0,
        "validation_errors": [],
        "llm_calls": calls,
    }


def executor(state: AgentState) -> dict:
    """Prepare the next plan step: parts, who does it, safety warnings; MTTR and priority once."""
    plan = [dict(step) for step in state["plan"]]
    index = state.get("current_step", 0)
    step = plan[index]
    parts = step.get("parts", [])
    step["parts_status"] = check_parts(parts) if parts else []
    missing = any(not part["in_stock"] for part in step["parts_status"])
    step["status"] = AWAITING_PART if missing else READY
    step["done_by"] = DONE_BY.get(step.get("level", OPERATOR), DONE_BY[OPERATOR])
    step["safety_warnings"] = _warnings_for(step)
    update = {"plan": plan, "current_step": index + 1}
    if index == 0 and state.get("asset_id"):
        stats = asset_stats(state["asset_id"])
        priority, reason = priority_for(stats)
        update |= {
            "estimated_mttr_h": stats["mttr_hours"],
            "priority": priority,
            "priority_reason": reason,
        }
    return update


def validate(state: AgentState) -> dict:
    """Check every step: a real manual page, parts checked, safety warnings carried over.

    After MAX_REVISIONS invalid plans the run is handed off.
    """
    plan = state.get("plan", [])
    errors = [] if plan else ["Empty plan: no step to carry out."]
    pages = _pages_by_wp()
    for number, step in enumerate(plan, start=1):
        wp, page = step.get("wp"), step.get("page")
        if page not in pages.get(wp, set()):
            errors.append(f"Step {number}: WP {wp} p. {page} is not in the manual.")
        if len(step.get("parts_status", [])) != len(step.get("parts", [])):
            errors.append(f"Step {number}: parts not checked.")
        if not set(_warnings_for(step)) <= set(step.get("safety_warnings", [])):
            errors.append(f"Step {number}: safety warnings of the manual missing.")
    revisions = state.get("revision_count", 0) + (1 if errors else 0)
    update = {"validation_errors": errors, "revision_count": revisions}
    if errors and revisions > config.MAX_REVISIONS:
        reason = f"Plan invalid after {config.MAX_REVISIONS} revisions: {'; '.join(errors)}"
        return {**update, "escalation_reason": reason}
    return update


def human_approval(state: AgentState) -> dict:
    """Pause for the supervisor (interrupt) and record the decision.

    Approve, edit (the edited plan is prepared and validated again), reject with a
    comment (the plan is revised; MAX_REVISIONS rejections end the run) or cancel.
    An unknown decision counts as cancel.
    """
    decision = interrupt(
        {
            "asset_id": state.get("asset_id"),
            "symptom": state.get("symptom"),
            "hypotheses": state.get("hypotheses", []),
            "plan": state.get("plan", []),
            "plan_notes": state.get("plan_notes", ""),
            "priority": state.get("priority"),
            "priority_reason": state.get("priority_reason"),
            "estimated_mttr_h": state.get("estimated_mttr_h"),
            "validation_errors": state.get("validation_errors", []),
            "question": "Approve, edit, reject (with a comment) or cancel this plan?",
        }
    )
    kind = decision.get("decision") if decision.get("decision") in DECISIONS else "cancel"
    update = {
        "approval": kind,
        "approver": decision.get("approver", ""),
        "supervisor_comment": decision.get("comment", ""),
    }
    if kind == "edit":
        update |= {"plan": decision.get("edits") or state["plan"], "current_step": 0}
    if kind == "reject":
        rejections = state.get("reject_count", 0) + 1
        update["reject_count"] = rejections
        if rejections >= config.MAX_REVISIONS:
            update["escalation_reason"] = f"Plan rejected {rejections} times by the supervisor"
    return update


def create_work_order(state: AgentState) -> dict:
    """Write the approved work order (Markdown + runtime row). Reachable only after approval."""
    if state.get("approval") != "approve":
        return {"escalation_reason": "Work order refused: the plan was not approved"}
    return {"work_order_id": save_work_order(state)}


def handoff_to_expert(state: AgentState) -> dict:
    """Safe exit without a work order; the reason stays in the state for respond."""
    return {"escalation_reason": state.get("escalation_reason") or "No sufficient evidence found"}


def respond(state: AgentState) -> dict:
    """Write the final answer: templates for hand-offs, cancellations, questions; LLM otherwise."""
    if state.get("escalation_reason"):
        return {"final_answer": _handoff_answer(state)}
    if state.get("intent") == "question":
        return {"final_answer": _question_answer(state)}
    if not state.get("work_order_id"):
        return {"final_answer": _cancelled_answer(state)}
    facts = {
        "machine": state.get("asset_id"),
        "symptom": state.get("symptom"),
        "hypotheses": state.get("hypotheses"),
        "plan": [_step_summary(step) for step in state.get("plan", [])],
        "work_order": state.get("work_order_id"),
        "priority": f"{state.get('priority')}: {state.get('priority_reason')}",
        "estimated_mttr_h": state.get("estimated_mttr_h"),
        "plan_notes": state.get("plan_notes"),
    }
    response = get_llm().invoke(
        [
            SystemMessage(RESPOND_PROMPT.format(facts=json.dumps(facts, ensure_ascii=False))),
            HumanMessage(state.get("request") or state["messages"][-1].content if state.get("messages") else ""),
        ]
    )
    return {"final_answer": response.content, "llm_calls": 1}


def _structured(
    schema: type[BaseModel], messages: list[BaseMessage]
) -> tuple[BaseModel | None, int]:
    """Ask for a structured answer; retry once with the parser error (§5.3).

    Returns:
        The parsed answer (None after two failures) and the number of LLM calls made.
    """
    llm = get_llm().with_structured_output(schema)
    try:
        return llm.invoke(messages), 1
    except _STRUCTURED_ERRORS as error:
        retry = HumanMessage(
            f"Your answer was invalid ({error}). Answer again with the JSON asked."
        )
        try:
            return llm.invoke([*messages, retry]), 2
        except _STRUCTURED_ERRORS:
            return None, 2


def _intake_problem(
    decision: IntakeDecision, asset: dict | None, symptom_id: int | None
) -> str | None:
    """Reason to hand off after intake, or None when the run can go on."""
    if decision.intent == "other":
        return "Out of scope: not a malfunction or a question about the fleet or the manual"
    if decision.intent == "question":
        return None
    if asset is None:
        named = f" ({decision.asset_id!r} is not GEN-01 to GEN-06)" if decision.asset_id else ""
        return f"Insufficient information: no known machine in the request{named}"
    if symptom_id is None:
        return "Symptom not in the manual: no troubleshooting procedure matches the description"
    return None


def _investigation_prompt(state: AgentState) -> str:
    """System prompt of diagnose_agent: diagnosis or question mode."""
    if state.get("intent") == "question":
        return ANSWER_PROMPT.format(
            as_of=config.AS_OF_DATE,
            asset_id=state.get("asset_id") or "none",
            max_tool_calls=config.MAX_TOOL_CALLS,
        )
    return DIAGNOSE_PROMPT.format(
        as_of=config.AS_OF_DATE,
        asset_id=state.get("asset_id"),
        equipment=state.get("equipment"),
        symptom_id=state.get("symptom_id"),
        symptom=state.get("symptom"),
        context=state.get("context") or "none",
        max_tool_calls=config.MAX_TOOL_CALLS,
    )


def _hypotheses(state: AgentState, messages: list[BaseMessage]) -> dict:
    """Turn the investigation into checked hypotheses, or hand off when none is valid."""
    symptom_id = state["symptom_id"]
    steps = lookup_fault_table(symptom_id)
    signals = ev.history_signals(state.get("evidence", []), symptom_id, steps)
    prompt = HYPOTHESES_PROMPT.format(
        max_hypotheses=config.MAX_HYPOTHESES,
        symptom_id=symptom_id,
        steps="\n".join(
            f"- step {s['step']}: {s['cause']} ({s['test_or_inspection']})" for s in steps
        ),
        signals="\n".join(f"- {signal}" for signal in signals) or "- none",
    )
    decision, calls = _structured(DiagnosisDecision, [*messages, HumanMessage(prompt)])
    update = {"llm_calls": calls}
    if decision is None:
        return {**update, "escalation_reason": "Invalid structured output in the diagnosis"}
    by_step = {step["step"]: step for step in steps}
    unique: dict[int, dict] = {}
    for h in decision.hypotheses:
        if h.step in by_step and h.step not in unique:
            unique[h.step] = {
                "step": h.step,
                "cause": by_step[h.step]["cause"],
                "level": by_step[h.step]["level"],
                "confidence": round(min(max(h.confidence, 0.0), 1.0), 2),
                "evidence": h.evidence,
            }
    ranked = sorted(unique.values(), key=lambda h: -h["confidence"])[: config.MAX_HYPOTHESES]
    if not ranked:
        return {**update, "escalation_reason": "No evidence: no hypothesis matches the fault table"}
    return {**update, "hypotheses": ranked, "diagnosis_status": decision.diagnosis_status}


def _planner_prompt(state: AgentState, steps: dict[int, dict]) -> str:
    """System prompt of the planner, with the candidate steps and the stock of their parts."""
    lines = [
        f"- step {number}: {step['test_or_inspection']} -> {step['corrective_action']} "
        f"(cause: {step['cause']}; done by: {DONE_BY[step['level']]}; "
        f"parts: {_stock_text(step['parts'])})"
        for number, step in steps.items()
    ]
    hypotheses = "\n".join(
        f"- step {h['step']} ({h['cause']}), confidence {h['confidence']}"
        for h in state.get("hypotheses", [])
    )
    return PLANNER_PROMPT.format(
        asset_id=state.get("asset_id"),
        symptom=state.get("symptom"),
        steps="\n".join(lines),
        hypotheses=hypotheses or "- none",
        comment=state.get("supervisor_comment") or "none",
        errors="; ".join(state.get("validation_errors", [])) or "none",
    )


def _stock_text(parts: list[str]) -> str:
    """Stock of the parts of a step, in words, for the planner."""
    if not parts:
        return "none"
    return "; ".join(
        f"{p['item']} in stock"
        if p["in_stock"]
        else f"{p['item']} out of stock (lead time {p['lead_time_days']} days)"
        for p in check_parts(parts)
    )


def _valid_order(order: list[int], steps: dict[int, dict]) -> list[int]:
    """Keep the known step numbers of the LLM's order, without repeats."""
    return list(dict.fromkeys(number for number in order if number in steps))


def _hypothesis_order(state: AgentState, steps: dict[int, dict]) -> list[int]:
    """Default order: the hypotheses first, then the other steps of the fault table."""
    first = [h["step"] for h in state.get("hypotheses", []) if h["step"] in steps]
    return list(dict.fromkeys([*first, *steps]))


def _plan_step(rank: int, step: dict, note: str) -> dict:
    """A plan step copied from the fault table (the executor adds parts status and warnings)."""
    return {
        "step": rank,
        "fault_step": step["step"],
        "test_or_inspection": step["test_or_inspection"],
        "action": step["corrective_action"],
        "cause": step["cause"],
        "level": step["level"],
        "parts": step["parts"],
        "wp": step["wp"],
        "page": step["page"],
        "note": note,
    }


def _warnings_for(step: dict) -> list[str]:
    """Safety warnings of the work packages a step refers to ("refer to WP 0015")."""
    text = f"{step.get('test_or_inspection', '')} {step.get('action', '')}"
    warnings = []
    for wp in dict.fromkeys(_WP_REFERENCE.findall(text)):
        warnings += manual_warnings(wp)[: config.MAX_WARNINGS_PER_STEP]
    return list(dict.fromkeys(warnings))


def _pages_by_wp() -> dict[str, set[int]]:
    """Pages of each work package, from the chunks of the manual."""
    pages: dict[str, set[int]] = {}
    for chunk in load_chunks().values():
        pages.setdefault(chunk["wp"], set()).update(chunk["pages"])
    return pages


def _step_summary(step: dict) -> dict:
    """The fields of a plan step the final answer needs."""
    keys = ("step", "action", "cause", "done_by", "status", "wp", "page", "note")
    return {key: step.get(key) for key in keys}


def _handoff_answer(state: AgentState) -> str:
    """Template of a hand-off: the reason and what was checked."""
    checked = [f"{call['name']}({json.dumps(call['args'])})" for call in state.get("tool_log", [])]
    return "\n".join(
        [
            "Escalated to an expert: no work order was created.",
            f"Machine: {state.get('asset_id') or 'unknown'}",
            f"Request: {state.get('request')}",
            f"Reason: {state.get('escalation_reason')}",
            f"Checked: {', '.join(checked) or 'nothing (stopped at intake)'}",
        ]
    )


def _question_answer(state: AgentState) -> str:
    """The LLM's answer to a question, followed by the sources found by the tools."""
    last = state["messages"][-1]
    answer = last.content if isinstance(last, AIMessage) else ""
    cited = ev.sources(state.get("evidence", []))[:MAX_SOURCES]
    return answer + ("\n\nSources: " + "; ".join(cited) if cited else "")


def _cancelled_answer(state: AgentState) -> str:
    """Template of a cancelled run."""
    return (
        f"Cancelled by the supervisor: no work order was created for {state.get('asset_id')} "
        f"({state.get('symptom')})."
    )
