"""All 10 nodes of the agent (Person 3).

intake → diagnose_agent → diagnose_tools → planner → executor → validate
→ human_approval → create_work_order → respond
              ↘ handoff_to_expert → respond

No `_next` field in state. Routers read real state fields and nodes return
partial updates.
"""

from __future__ import annotations

import json
import re
import uuid
from pathlib import Path
from typing import Any

from langchain_core.messages import HumanMessage, AIMessage, SystemMessage, ToolMessage
from langchain_ollama import ChatOllama
from langgraph.types import interrupt
from pydantic import BaseModel, Field

from industrial_maintenance_assistant.config import (
    LLM_MODEL, MAX_TOOL_CALLS, MAX_REVISIONS, RECURSION_LIMIT, OLLAMA_BASE_URL,
    WORK_ORDERS_DIR, SYMPTOM_MATCH_THRESHOLD, SYMPTOM_CANDIDATES,
    OLLAMA_NUM_CTX, OLLAMA_TEMPERATURE
)
from industrial_maintenance_assistant.agent.state import AgentState
from industrial_maintenance_assistant.agent.tools import get_tools
from industrial_maintenance_assistant.agent.prompts import (
    INTAKE_PROMPT, INTAKE_WITH_CANDIDATES_PROMPT, DIAGNOSE_PROMPT,
    PLANNER_PROMPT, RESPOND_PROMPT
)

_llm = None


def get_llm():
    global _llm
    if _llm is None:
        _llm = ChatOllama(
            base_url=OLLAMA_BASE_URL,
            model=LLM_MODEL,
            temperature=OLLAMA_TEMPERATURE,
            num_ctx=OLLAMA_NUM_CTX,
        )
    return _llm


# ---------------------------------------------------------------------------
# Pydantic schemas for structured output
# ---------------------------------------------------------------------------
class SymptomPick(BaseModel):
    """LLM picks ONE symptom_id from the top-3 candidates, or None."""
    symptom_id: int | None = Field(
        description="Chosen symptom_id from the candidates, or None if none fits."
    )


class DiagnosisOutput(BaseModel):
    hypotheses: list[dict] = Field(default_factory=list)
    diagnosis_status: str = Field(default="uncertain")
    needs_more_tools: bool = Field(default=False)


class PlanOutput(BaseModel):
    plan: list[dict] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Node 1: intake
# ---------------------------------------------------------------------------
async def intake(state: AgentState) -> dict[str, Any]:
    request = state.get("request", "")

    from data_tools.tools import match_symptom, get_asset

    candidates = match_symptom(request, k=SYMPTOM_CANDIDATES)

    if not candidates:
        return {
            "symptom": request,
            "symptom_id": None,
            "asset_id": None,
            "equipment": None,
            "candidates": [],
            "context": "",
            "tool_calls_count": 0,
            "escalation_reason": "Symptom not in the manual: no match_symptom candidate above threshold",
            "messages": [HumanMessage(content=request)],
        }

    candidates_str = "\n".join(
        f"- symptom_id {c['symptom_id']}: {c['symptom']} (similarity: {c['similarity']})"
        for c in candidates
    )
    response = await get_llm().ainvoke([
        SystemMessage(content=INTAKE_WITH_CANDIDATES_PROMPT.format(
            candidates=candidates_str,
            symptom=request
        ))
    ])

    try:
        pick = await get_llm().with_structured_output(SymptomPick).ainvoke([
            SystemMessage(content=INTAKE_WITH_CANDIDATES_PROMPT.format(
                candidates=candidates_str,
                symptom=request
            ))
        ])
        chosen = pick.symptom_id
        ids = {c["symptom_id"] for c in candidates}
        if chosen not in ids:
            return {
                "symptom": request,
                "symptom_id": None,
                "asset_id": None,
                "equipment": None,
                "candidates": candidates,
                "context": "",
                "tool_calls_count": 0,
                "escalation_reason": "Symptom not in the manual: LLM picked invalid candidate",
                "messages": [HumanMessage(content=request)],
            }
    except Exception:
        chosen = candidates[0]["symptom_id"]

    state["symptom_id"] = chosen

    asset_id = None
    equipment = None
    asset_match = re.search(r'GEN[-\s#]*(\d+)', request, re.I)
    if asset_match:
        candidate_asset = f"GEN-{int(asset_match.group(1)):02d}"
        try:
            asset = get_asset(candidate_asset)
            if asset:
                asset_id = candidate_asset
                equipment = asset["model"]
        except ValueError:
            pass

    if asset_id is None:
        return {
            "symptom": request,
            "symptom_id": chosen,
            "asset_id": None,
            "equipment": None,
            "candidates": candidates,
            "context": "",
            "tool_calls_count": 0,
            "escalation_reason": "No asset_id mentioned in request",
            "messages": [HumanMessage(content=request)],
        }

    return {
        "symptom": request,
        "symptom_id": chosen,
        "asset_id": asset_id,
        "equipment": equipment,
        "candidates": candidates,
        "context": "",
        "tool_calls_count": 0,
        "escalation_reason": None,
        "messages": [HumanMessage(content=request)],
    }


# ---------------------------------------------------------------------------
# Node 2: diagnose_agent (LLM with tools - ReAct)
# ---------------------------------------------------------------------------
async def diagnose_agent(state: AgentState) -> dict[str, Any]:
    asset_id = state.get("asset_id") or "unknown"
    equipment = state.get("equipment") or "unknown"
    symptom = state.get("symptom") or ""
    symptom_id = state.get("symptom_id")

    if state.get("tool_calls_count", 0) >= MAX_TOOL_CALLS:
        return {
            "escalation_reason": f"Max tool calls ({MAX_TOOL_CALLS}) reached without confirmed diagnosis",
            "messages": [],
        }

    llm_with_tools = get_llm().bind_tools(get_tools())
    response = await llm_with_tools.ainvoke([
        SystemMessage(content=DIAGNOSE_PROMPT.format(
            asset_id=asset_id,
            equipment=equipment,
            symptom=symptom,
            symptom_id=symptom_id if symptom_id is not None else "not yet determined",
            max_tool_calls=MAX_TOOL_CALLS
        ))
    ] + state.get("messages", []))

    new_messages = state.get("messages", []) + [response]
    new_count = state.get("tool_calls_count", 0) + 1

    if hasattr(response, "tool_calls") and response.tool_calls:
        if new_count >= MAX_TOOL_CALLS:
            return {
                "escalation_reason": f"Max tool calls ({MAX_TOOL_CALLS}) reached",
                "messages": new_messages,
                "tool_calls_count": new_count,
            }
        return {
            "messages": new_messages,
            "tool_calls_count": new_count,
        }

    # No tool calls: parse structured output
    try:
        parsed = await get_llm().with_structured_output(DiagnosisOutput).ainvoke([
            SystemMessage(content=DIAGNOSE_PROMPT.format(
                asset_id=asset_id,
                equipment=equipment,
                symptom=symptom,
                symptom_id=symptom_id if symptom_id is not None else "not yet determined",
                max_tool_calls=MAX_TOOL_CALLS
            )),
            HumanMessage(content="Your previous response was not valid structured output. "
                               "Please return valid JSON with hypotheses, diagnosis_status, "
                               "and needs_more_tools fields."),
        ])
    except Exception:
        return {
            "escalation_reason": "Invalid structured output after retry",
            "messages": new_messages,
            "tool_calls_count": new_count,
        }

    return {
        "hypotheses": parsed.hypotheses,
        "diagnosis_status": parsed.diagnosis_status,
        "messages": new_messages,
        "tool_calls_count": new_count,
    }


# ---------------------------------------------------------------------------
# Node 3: diagnose_tools
# ---------------------------------------------------------------------------
async def diagnose_tools(state: AgentState) -> dict[str, Any]:
    tools = {t.name: t for t in get_tools()}
    message = state["messages"][-1]

    if not (isinstance(message, AIMessage) and getattr(message, "tool_calls", None)):
        return {}

    results = []
    evidence_entries = []

    for tc in message.tool_calls:
        tool = tools.get(tc["name"])
        if not tool:
            results.append(ToolMessage(
                tool_call_id=tc["id"],
                content=f"Unknown tool: {tc['name']}"
            ))
            continue
        try:
            result = await tool.ainvoke(tc.get("args", {}))
            content = json.dumps(result, default=str, ensure_ascii=False)
            content = content[:3000] + ("... [truncated]" if len(content) > 3000 else "")
            results.append(ToolMessage(
                tool_call_id=tc["id"],
                content=content
            ))

            tool_name = tc["name"]
            args = tc.get("args", {})
            if tool_name == "search_manual_tool":
                for chunk in result:
                    evidence_entries.append({
                        "source": "manual",
                        "wp": chunk.get("wp"),
                        "page": chunk.get("page"),
                        "text": chunk.get("text", "")[:200],
                        "query": args.get("query", ""),
                    })
            elif tool_name == "lookup_fault_table_tool":
                for step in result:
                    evidence_entries.append({
                        "source": "fault_table",
                        "symptom_id": step.get("symptom_id"),
                        "step": step.get("step"),
                        "wp": step.get("wp"),
                        "page": step.get("page"),
                        "test_or_inspection": step.get("test_or_inspection"),
                        "corrective_action": step.get("corrective_action"),
                        "cause": step.get("cause"),
                        "parts": step.get("parts", []),
                    })
            elif tool_name == "query_incidents_tool":
                for inc in result:
                    evidence_entries.append({
                        "source": "incidents",
                        "incident_id": inc.get("incident_id"),
                        "date": inc.get("date"),
                        "asset_id": inc.get("asset_id"),
                        "symptom_id": inc.get("symptom_id"),
                        "cause": inc.get("cause"),
                        "action": inc.get("action"),
                    })
            elif tool_name == "asset_stats_tool":
                evidence_entries.append({
                    "source": "asset_stats",
                    "asset_id": args.get("asset_id"),
                    "mtbf_days": result.get("mtbf_days"),
                    "mttr_hours": result.get("mttr_hours"),
                    "failures_last_window": result.get("failures_last_window"),
                    "repeat_failure": result.get("repeat_failure"),
                })
        except Exception as e:
            results.append(ToolMessage(
                tool_call_id=tc["id"],
                content=f"Error: {e!s}"
            ))

    existing_evidence = state.get("evidence", [])
    return {
        "messages": results,
        "evidence": existing_evidence + evidence_entries,
    }


# ---------------------------------------------------------------------------
# Node 4: planner
# ---------------------------------------------------------------------------
async def planner(state: AgentState) -> dict[str, Any]:
    asset_id = state.get("asset_id", "unknown")
    equipment = state.get("equipment", "unknown")
    symptom = state.get("symptom", "")
    symptom_id = state.get("symptom_id")
    hypotheses = state.get("hypotheses", [])
    supervisor_comment = state.get("supervisor_comment", "")

    plan_steps = []
    if symptom_id is not None:
        from data_tools.tools import lookup_fault_table
        fault_steps = lookup_fault_table(symptom_id=symptom_id)
        for fs in fault_steps:
            plan_steps.append({
                "step": fs.get("step", 0),
                "action": fs.get("corrective_action", ""),
                "wp": fs.get("wp", ""),
                "page": fs.get("page", 0),
                "parts": fs.get("parts", []),
                "cause": fs.get("cause", ""),
                "test_or_inspection": fs.get("test_or_inspection", ""),
                "safety_warnings": [],
            })

    prompt = PLANNER_PROMPT.format(
        asset_id=asset_id,
        equipment=equipment,
        symptom=symptom,
        hypotheses=hypotheses if hypotheses else "[]",
        plan_steps=plan_steps,
        supervisor_comment=supervisor_comment,
    )

    try:
        parsed = await get_llm().with_structured_output(PlanOutput).ainvoke([
            SystemMessage(content=prompt),
        ])
    except Exception:
        parsed = PlanOutput(plan=plan_steps)

    llm_plan = parsed.plan if parsed.plan else plan_steps

    final_plan = []
    for i, step in enumerate(llm_plan, 1):
        matched = None
        for cs in plan_steps:
            if cs.get("step") == step.get("step") or cs.get("action") == step.get("action"):
                matched = cs
                break
        if matched:
            final_plan.append({
                "step": i,
                "action": matched.get("action", step.get("action", "")),
                "wp": matched.get("wp", ""),
                "page": matched.get("page", 0),
                "parts": matched.get("parts", []),
                "cause": matched.get("cause", ""),
                "test_or_inspection": matched.get("test_or_inspection", ""),
                "safety_warnings": matched.get("safety_warnings", []),
            })
        else:
            final_plan.append({
                "step": i,
                "action": step.get("action", ""),
                "wp": step.get("wp", ""),
                "page": step.get("page", 0),
                "parts": step.get("parts", []),
                "cause": step.get("cause", ""),
                "test_or_inspection": step.get("test_or_inspection", ""),
                "safety_warnings": step.get("safety_warnings", []),
            })

    return {
        "plan": final_plan,
        "current_step": 0,
        "validation_errors": [],
        "messages": [],
    }


# ---------------------------------------------------------------------------
# Node 5: executor
# ---------------------------------------------------------------------------
async def executor(state: AgentState) -> dict[str, Any]:
    plan = state.get("plan", [])
    step_idx = state.get("current_step", 0)

    if step_idx >= len(plan):
        return {}

    step = plan[step_idx]
    from data_tools.tools import check_parts, asset_stats
    parts = step.get("parts", [])
    step["parts_status"] = check_parts(parts) if parts else []
    step["all_parts_in_stock"] = all(p.get("in_stock") for p in step.get("parts_status", []))
    if state.get("asset_id"):
        step["estimated_mttr_h"] = asset_stats(state["asset_id"]).get("mttr_hours") or 0

    return {
        "current_step": step_idx + 1,
    }


# ---------------------------------------------------------------------------
# Node 6: validate
# ---------------------------------------------------------------------------
async def validate(state: AgentState) -> dict[str, Any]:
    errors = []
    plan = state.get("plan", [])

    if not plan:
        errors.append("Plan vide: aucune étape définie")

    for i, step in enumerate(plan):
        wp = step.get("wp", "")
        page = step.get("page", 0)
        if not wp:
            errors.append(f"Step {i+1}: missing WP")
        elif not page:
            errors.append(f"Step {i+1}: missing page")

        parts_status = step.get("parts_status", [])
        if not parts_status and step.get("parts"):
            errors.append(f"Step {i+1}: parts not checked ({step.get('parts')})")

        if not step.get("safety_warnings") and step.get("test_or_inspection"):
            errors.append(f"Step {i+1}: missing safety warnings")

    rv = state.get("revision_count", 0)
    if errors and rv >= MAX_REVISIONS:
        return {
            "validation_errors": errors,
            "escalation_reason": f"Plan invalid after {MAX_REVISIONS} revisions: {'; '.join(errors)}",
        }
    return {
        "validation_errors": errors,
        "revision_count": rv + (1 if errors else 0),
    }


# ---------------------------------------------------------------------------
# Node 7: human_approval
# ---------------------------------------------------------------------------
async def human_approval(state: AgentState) -> dict[str, Any]:
    decision = interrupt({
        "asset_id": state.get("asset_id"),
        "symptom": state.get("symptom"),
        "plan": state.get("plan"),
        "evidence": state.get("evidence", []),
        "message": "Approve before creating work order?",
    })

    kind = decision.get("decision")
    if kind == "edit":
        return {
            "approval": kind,
            "plan": decision.get("edits") or state.get("plan", []),
            "revision_count": 0,
            "supervisor_comment": decision.get("comment", ""),
        }
    if kind == "reject":
        return {
            "approval": kind,
            "supervisor_comment": decision.get("comment", ""),
            "revision_count": 0,
        }
    return {
        "approval": kind,
        "approver": decision.get("approver", ""),
    }


# ---------------------------------------------------------------------------
# Node 8: create_work_order
# ---------------------------------------------------------------------------
async def create_work_order(state: AgentState) -> dict[str, Any]:
    if state.get("approval") != "approve":
        return {
            "escalation_reason": "Work order creation refused: approval not granted",
        }

    WORK_ORDERS_DIR.mkdir(parents=True, exist_ok=True)
    existing_wos = []
    if WORK_ORDERS_DIR.exists():
        for f in WORK_ORDERS_DIR.glob("WO-*.md"):
            try:
                num = int(f.stem.split("-")[1])
                existing_wos.append(num)
            except (ValueError, IndexError):
                pass
    next_num = max(existing_wos, default=0) + 1
    wo_id = f"WO-{next_num:04d}"

    content = f"# Work Order {wo_id}\n\n"
    content += f"**Asset:** {state.get('asset_id')}\n"
    content += f"**Symptom:** {state.get('symptom')}\n"
    content += f"**Plan:**\n"
    for i, step in enumerate(state.get("plan", []), 1):
        content += f"{i}. {step.get('action')} [{step.get('wp')} p.{step.get('page')}]\n"

    (WORK_ORDERS_DIR / f"{wo_id}.md").write_text(content, encoding="utf-8")
    return {
        "work_order_id": wo_id,
    }


# ---------------------------------------------------------------------------
# Node 9: handoff_to_expert
# ---------------------------------------------------------------------------
async def handoff_to_expert(state: AgentState) -> dict[str, Any]:
    if not state.get("escalation_reason"):
        state["escalation_reason"] = "No sufficient evidence found"
    return {}


# ---------------------------------------------------------------------------
# Node 10: respond
# ---------------------------------------------------------------------------
async def respond(state: AgentState) -> dict[str, Any]:
    escalation = state.get("escalation_reason")
    if escalation:
        # Gabarit en code pour handoff / annulation
        final = (
            f"**Maintenance Assistant — Escalation**\n\n"
            f"Asset: {state.get('asset_id') or 'unknown'}\n"
            f"Symptom: {state.get('symptom') or 'unknown'}\n"
            f"Reason: {escalation}\n"
            f"No work order was created.\n"
        )
    elif not state.get("approval"):
        final = (
            f"**Maintenance Assistant — Cancelled**\n\n"
            f"Asset: {state.get('asset_id') or 'unknown'}\n"
            f"Symptom: {state.get('symptom') or 'unknown'}\n"
            f"The intervention was cancelled. No work order was created.\n"
        )
    else:
        response = await get_llm().ainvoke([
            SystemMessage(content=RESPOND_PROMPT.format(
                asset_id=state.get("asset_id") or "unknown",
                symptom=state.get("symptom") or "unknown",
                diagnosis_status=state.get("diagnosis_status") or "unknown",
                hypotheses=state.get("hypotheses") or [],
                plan=state.get("plan") or [],
                evidence=state.get("evidence") or [],
                work_order_id=state.get("work_order_id") or "none",
                escalation_reason=state.get("escalation_reason") or "none",
            ))
        ])
        final = response.content

    return {
        "final_answer": final,
        "messages": [],
    }

# ---------------------------------------------------------------------------
# Routing functions (read real state fields, no _next)
# ---------------------------------------------------------------------------
def route_intake(state: AgentState) -> str:
    if state.get("escalation_reason"):
        return "handoff_to_expert"
    return "diagnose_agent"


def route_diagnose(state: AgentState) -> str:
    if state.get("escalation_reason"):
        return "handoff_to_expert"
    last = state["messages"][-1] if state.get("messages") else None
    if last and getattr(last, "tool_calls", None):
        return "diagnose_tools"
    return "planner"


def route_planner(state: AgentState) -> str:
    return "executor"


def route_executor(state: AgentState) -> str:
    if state.get("current_step", 0) < len(state.get("plan", [])):
        return "executor"
    return "validate"


def route_validate(state: AgentState) -> str:
    if state.get("escalation_reason"):
        return "handoff_to_expert"
    if state.get("validation_errors"):
        return "planner"
    return "human_approval"


def route_approval(state: AgentState) -> str:
    return {
        "approve": "create_work_order",
        "edit": "validate",
        "reject": "planner",
    }.get(state.get("approval"), "respond")


def route_work_order(state: AgentState) -> str:
    return "respond"


def route_handoff(state: AgentState) -> str:
    return "respond"
