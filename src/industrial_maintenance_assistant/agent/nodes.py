"""All 10 nodes of the agent (Person 3).

intake → diagnose_agent → diagnose_tools → planner → executor → validate
→ human_approval → create_work_order → respond
              ↘ handoff_to_expert → respond

All nodes are SYNC (graph.stream is synchronous). No `_next` field in state.
Routers read real state fields and nodes return partial updates.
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
    """LLM picks ONE symptom_id from the top-3 candidates, or null."""
    symptom_id: int | None = Field(
        description="Chosen symptom_id from the candidates, or null if none fits."
    )


class Hypothesis(BaseModel):
    step: int = Field(description="Step number in the fault table")
    cause: str = Field(description="Short cause name from the fault table")
    confidence: float = Field(description="Confidence score 0.0 to 1.0")
    evidence: list[str] = Field(default_factory=list, description="WP, page, incident ids")


class DiagnosisOutput(BaseModel):
    hypotheses: list[Hypothesis] = Field(default_factory=list)
    diagnosis_status: str = Field(default="uncertain")
    needs_more_tools: bool = Field(default=False)


class PlanOutput(BaseModel):
    plan: list[dict] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Node 1: intake
# ---------------------------------------------------------------------------
def intake(state: AgentState) -> dict[str, Any]:
    request = state.get("request", "")

    from industrial_maintenance_assistant.data_tools.tools import match_symptom, get_asset

    # Check asset FIRST (no cost), before embeddings
    asset_match = re.search(r'GEN[-\s#]*(\d+)', request, re.I)
    asset_id = None
    equipment = None
    escalation_reason = None

    if asset_match:
        candidate_asset = f"GEN-{int(asset_match.group(1)):02d}"
        try:
            asset = get_asset(candidate_asset)
            if asset:
                asset_id = candidate_asset
                equipment = asset["model"]
        except ValueError:
            escalation_reason = f"Unknown asset_id '{candidate_asset}'"
    else:
        escalation_reason = "No asset_id mentioned in request"

    # Remove asset mention from text before symptom matching
    symptom_text = re.sub(r'GEN[-\s#]*\d+', '', request, flags=re.I).strip()
    if not symptom_text:
        symptom_text = request

    # Get top-3 symptom candidates from embeddings layer (in CODE, not LLM tool)
    candidates = match_symptom(symptom_text, k=SYMPTOM_CANDIDATES)

    if not candidates:
        return {
            "symptom": symptom_text,
            "symptom_id": None,
            "asset_id": asset_id,
            "equipment": equipment,
            "candidates": [],
            "context": "",
            "tool_calls_count": 0,
            "escalation_reason": escalation_reason or "Symptom not in the manual: no match_symptom candidate above threshold",
            "messages": [],
        }

    # Let the LLM pick one candidate from the top-3 (§6.4)
    candidates_str = "\n".join(
        f"- symptom_id {c['symptom_id']}: {c['symptom']} (similarity: {c['similarity']})"
        for c in candidates
    )
    try:
        pick = get_llm().with_structured_output(SymptomPick).invoke([
            SystemMessage(content=INTAKE_WITH_CANDIDATES_PROMPT.format(
                candidates=candidates_str,
                symptom=symptom_text
            ))
        ])
        chosen = pick.symptom_id
        ids = {c["symptom_id"] for c in candidates}
        if chosen not in ids:
            return {
                "symptom": symptom_text,
                "symptom_id": None,
                "asset_id": asset_id,
                "equipment": equipment,
                "candidates": candidates,
                "context": "",
                "tool_calls_count": 0,
                "escalation_reason": "Symptom not in the manual: LLM picked invalid candidate",
                "messages": [],
            }
    except Exception:
        # One retry, then handoff
        try:
            pick = get_llm().with_structured_output(SymptomPick).invoke([
                SystemMessage(content=INTAKE_WITH_CANDIDATES_PROMPT.format(
                    candidates=candidates_str,
                    symptom=symptom_text
                )),
                HumanMessage(content="Your previous response was invalid. "
                                   "Choose one symptom_id from the candidates, or null."),
            ])
            chosen = pick.symptom_id
            ids = {c["symptom_id"] for c in candidates}
            if chosen not in ids:
                raise ValueError("Invalid candidate on retry")
        except Exception:
            return {
                "symptom": symptom_text,
                "symptom_id": None,
                "asset_id": asset_id,
                "equipment": equipment,
                "candidates": candidates,
                "context": "",
                "tool_calls_count": 0,
                "escalation_reason": "Symptom not in the manual: LLM failed to pick a valid candidate",
                "messages": [],
            }

    if asset_id is None:
        return {
            "symptom": symptom_text,
            "symptom_id": chosen,
            "asset_id": None,
            "equipment": None,
            "candidates": candidates,
            "context": "",
            "tool_calls_count": 0,
            "escalation_reason": escalation_reason or "No asset_id mentioned in request",
            "messages": [],
        }

    return {
        "symptom": symptom_text,
        "symptom_id": chosen,
        "asset_id": asset_id,
        "equipment": equipment,
        "candidates": candidates,
        "context": "",
        "tool_calls_count": 0,
        "escalation_reason": None,
        "messages": [],
    }

# ---------------------------------------------------------------------------
# Node 2: diagnose_agent (LLM with tools - ReAct)
# ---------------------------------------------------------------------------
def diagnose_agent(state: AgentState) -> dict[str, Any]:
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
    response = llm_with_tools.invoke([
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

    # No tool calls: parse structured output WITH message history
    try:
        parsed = get_llm().with_structured_output(DiagnosisOutput).invoke([
            SystemMessage(content=DIAGNOSE_PROMPT.format(
                asset_id=asset_id,
                equipment=equipment,
                symptom=symptom,
                symptom_id=symptom_id if symptom_id is not None else "not yet determined",
                max_tool_calls=MAX_TOOL_CALLS
            )),
        ] + new_messages)
    except Exception:
        return {
            "escalation_reason": "Invalid structured output after retry",
            "messages": new_messages,
            "tool_calls_count": new_count,
        }

    # Filter hypotheses: step must exist in fault table for this symptom
    valid_steps = set()
    if symptom_id is not None:
        from industrial_maintenance_assistant.data_tools.tools import lookup_fault_table
        for fs in lookup_fault_table(symptom_id=symptom_id):
            valid_steps.add(fs.get("step"))

    filtered_hypotheses = []
    for h in parsed.hypotheses:
        if h.step in valid_steps or not valid_steps:
            filtered_hypotheses.append({
                "step": h.step,
                "cause": h.cause,
                "confidence": h.confidence,
                "evidence": h.evidence,
            })

    if not filtered_hypotheses:
        return {
            "escalation_reason": "No evidence: no valid hypotheses found",
            "messages": new_messages,
            "tool_calls_count": new_count,
        }

    return {
        "hypotheses": filtered_hypotheses,
        "diagnosis_status": parsed.diagnosis_status,
        "messages": new_messages,
        "tool_calls_count": new_count,
    }


# ---------------------------------------------------------------------------
# Node 3: diagnose_tools
# ---------------------------------------------------------------------------
def diagnose_tools(state: AgentState) -> dict[str, Any]:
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
            result = tool.invoke(tc.get("args", {}))
            # Serialize to JSON, truncate per-chunk to avoid context overflow
            content = json.dumps(result, default=str, ensure_ascii=False)
            # Compact: keep only essential fields per tool type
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
                        "chunk_id": chunk.get("chunk_id"),
                        "pages": chunk.get("pages", []),
                        "text": chunk.get("text", "")[:700],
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
                    "open_incidents": result.get("open_incidents", []),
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
def planner(state: AgentState) -> dict[str, Any]:
    asset_id = state.get("asset_id", "unknown")
    equipment = state.get("equipment", "unknown")
    symptom = state.get("symptom", "")
    symptom_id = state.get("symptom_id")
    hypotheses = state.get("hypotheses", [])
    supervisor_comment = state.get("supervisor_comment", "")

    # Build steps from lookup_fault_table in CODE — LLM only orders/prioritizes
    plan_steps = []
    if symptom_id is not None:
        from industrial_maintenance_assistant.data_tools.tools import lookup_fault_table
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

    # Order by hypothesis step numbers first (most probable cause first)
    hyp_steps = [h.get("step") for h in hypotheses if h.get("step") is not None]
    by_step = {s["step"]: s for s in plan_steps}
    ordered = [by_step[i] for i in dict.fromkeys(hyp_steps) if i in by_step]
    ordered += [s for s in plan_steps if s not in ordered]

    # Final plan: order determined in code (no LLM reordering)
    final_plan = []
    seen = set()
    for s in ordered:
        final_plan.append({
            "step": len(final_plan) + 1,
            "action": s.get("action", ""),
            "wp": s.get("wp", ""),
            "page": s.get("page", 0),
            "parts": s.get("parts", []),
            "cause": s.get("cause", ""),
            "test_or_inspection": s.get("test_or_inspection", ""),
            "safety_warnings": [],
        })
        seen.add(s["step"])

    return {
        "plan": final_plan,
        "current_step": 0,
        "validation_errors": [],
        "messages": [],
    }


# ---------------------------------------------------------------------------
# Node 5: executor
# ---------------------------------------------------------------------------
def executor(state: AgentState) -> dict[str, Any]:
    plan = state.get("plan", [])
    step_idx = state.get("current_step", 0)

    if step_idx >= len(plan):
        return {}

    # Enrich all steps once (idempotent) — not per step
    from industrial_maintenance_assistant.data_tools.tools import check_parts, asset_stats
    new_plan = []
    for i, step in enumerate(plan):
        new_step = dict(step)
        parts = step.get("parts", [])
        new_step["parts_status"] = check_parts(parts) if parts else []
        new_step["all_parts_in_stock"] = all(p.get("in_stock") for p in new_step["parts_status"])
        new_plan.append(new_step)

    mttr = None
    if state.get("asset_id"):
        mttr = asset_stats(state["asset_id"]).get("mttr_hours") or 0
    for s in new_plan:
        s["estimated_mttr_h"] = mttr

    return {
        "plan": new_plan,
        "current_step": step_idx + 1,
        "estimated_mttr_h": mttr,
    }


# ---------------------------------------------------------------------------
# Node 6: validate
# ---------------------------------------------------------------------------
def validate(state: AgentState) -> dict[str, Any]:
    errors = []
    plan = state.get("plan", [])

    if not plan:
        errors.append("Empty plan: no steps defined")

    # Enrich steps with parts_status and MTTR (same as executor) so edited plans pass
    from industrial_maintenance_assistant.data_tools.tools import check_parts, asset_stats
    new_plan = []
    for i, step in enumerate(plan):
        new_step = dict(step)
        parts = step.get("parts", [])
        new_step["parts_status"] = check_parts(parts) if parts else []
        new_step["all_parts_in_stock"] = all(p.get("in_stock") for p in new_step["parts_status"])
        new_plan.append(new_step)

    mttr = None
    if state.get("asset_id"):
        mttr = asset_stats(state["asset_id"]).get("mttr_hours") or 0
    for s in new_plan:
        s["estimated_mttr_h"] = mttr

    for i, step in enumerate(new_plan):
        wp = step.get("wp", "")
        page = step.get("page", 0)
        if not wp:
            errors.append(f"Step {i+1}: missing WP")
        elif not page:
            errors.append(f"Step {i+1}: missing page")

        # safety_warnings are informational, not blocking
        parts_status = step.get("parts_status", [])
        if not parts_status and step.get("parts"):
            errors.append(f"Step {i+1}: parts not checked ({step.get('parts')})")

    rv = state.get("revision_count", 0)
    if errors and rv >= MAX_REVISIONS:
        return {
            "validation_errors": errors,
            "escalation_reason": f"Plan invalid after {MAX_REVISIONS} revisions: {'; '.join(errors)}",
        }
    return {
        "validation_errors": errors,
        "revision_count": rv + (1 if errors else 0),
        "plan": new_plan,
        "estimated_mttr_h": mttr,
    }

# ---------------------------------------------------------------------------
# Node 7: human_approval
# ---------------------------------------------------------------------------
def human_approval(state: AgentState) -> dict[str, Any]:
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
            "plan_notes": decision.get("comment", ""),
        }
    if kind == "reject":
        reject_count = state.get("reject_count", 0) + 1
        update = {
            "approval": kind,
            "supervisor_comment": decision.get("comment", ""),
            "reject_count": reject_count,
            "plan_notes": decision.get("comment", ""),
        }
        if reject_count >= 2:
            update["escalation_reason"] = "Plan rejected twice by supervisor"
        return update
    return {
        "approval": kind,
        "approver": decision.get("approver", ""),
    }


# ---------------------------------------------------------------------------
# Node 8: create_work_order
# ---------------------------------------------------------------------------
def create_work_order(state: AgentState) -> dict[str, Any]:
    if state.get("approval") != "approve":
        return {
            "escalation_reason": "Work order creation refused: approval not granted",
        }

    WORK_ORDERS_DIR.mkdir(parents=True, exist_ok=True)

    # WO-0001… séquentiel depuis le max existant (fichiers + base incidents)
    nums = []
    if WORK_ORDERS_DIR.exists():
        for f in WORK_ORDERS_DIR.glob("WO-*.md"):
            try:
                nums.append(int(f.stem.split("-")[1]))
            except (ValueError, IndexError):
                pass

    from contextlib import closing
    from industrial_maintenance_assistant.data_tools.store import connect_incidents
    with closing(connect_incidents()) as c:
        row = c.execute("SELECT MAX(CAST(SUBSTR(wo_id, 4) AS INTEGER)) FROM incidents").fetchone()
        if row and row[0]:
            nums.append(int(row[0]))

    next_num = max(nums, default=0) + 1
    wo_id = f"WO-{next_num:04d}"

    content = f"# Work Order {wo_id}\n\n"
    content += f"**Asset:** {state.get('asset_id')}\n"
    content += f"**Symptom:** {state.get('symptom')}\n"
    content += f"**Approver:** {state.get('approver', 'n/a')}\n"
    content += f"**Supervisor comment:** {state.get('supervisor_comment', 'n/a')}\n"
    content += f"**Plan notes:** {state.get('plan_notes', 'n/a')}\n"
    content += f"**Plan:**\n"
    for i, step in enumerate(state.get("plan", []), 1):
        parts_status = step.get("parts_status", [])
        parts_info = ", ".join(
            f"{p.get('item', '')} ({'in stock' if p.get('in_stock') else 'OUT OF STOCK'})"
            for p in parts_status
        ) or "no parts"
        content += f"{i}. {step.get('action')} [{step.get('wp')} p.{step.get('page')}] — parts: {parts_info}\n"
    if state.get("estimated_mttr_h") is not None:
        content += f"\n**Estimated MTTR:** {state.get('estimated_mttr_h')} hours\n"

    (WORK_ORDERS_DIR / f"{wo_id}.md").write_text(content, encoding="utf-8")

    # Étape 5: ligne en base pour le WO
    from contextlib import closing
    from industrial_maintenance_assistant.data_tools.store import connect_incidents
    from datetime import date
    import uuid as _uuid
    try:
        with closing(connect_incidents()) as c:
            c.execute(
                """INSERT INTO incidents
                   (incident_id, date, asset_id, type, symptom_id, step,
                    symptom_text, cause, action, parts_used, downtime_h,
                    technician, wo_id, resolved)
                   VALUES (?, ?, ?, 'preventive', NULL, NULL, ?, 'work_order',
                           ?, 0.0, 'system', ?, 0)""",
                (str(_uuid.uuid4()), date.today().isoformat(),
                 state.get("asset_id"),
                 f"Work order {wo_id} created for {state.get('symptom')}",
                 "",
                 wo_id),
            )
            c.commit()
    except Exception:
        pass  # Ne fait pas échouer la création du WO si la DB échoue

    return {
        "work_order_id": wo_id,
    }


# ---------------------------------------------------------------------------
# Node 9: handoff_to_expert
# ---------------------------------------------------------------------------
def handoff_to_expert(state: AgentState) -> dict[str, Any]:
    return {
        "escalation_reason": state.get("escalation_reason") or "No sufficient evidence found",
    }


# ---------------------------------------------------------------------------
# Node 10: respond
# ---------------------------------------------------------------------------
def respond(state: AgentState) -> dict[str, Any]:
    escalation = state.get("escalation_reason")
    approval = state.get("approval")

    if escalation:
        # Gabarit en code pour handoff
        final = (
            f"**Maintenance Assistant — Escalation to Expert**\n\n"
            f"Asset: {state.get('asset_id') or 'unknown'}\n"
            f"Symptom: {state.get('symptom') or 'unknown'}\n"
            f"Reason: {escalation}\n"
            f"No work order was created.\n"
        )
    elif approval != "approve":
        # Annulation ou rejet
        final = (
            f"**Maintenance Assistant — Cancelled**\n\n"
            f"Asset: {state.get('asset_id') or 'unknown'}\n"
            f"Symptom: {state.get('symptom') or 'unknown'}\n"
            f"The intervention was cancelled. No work order was created.\n"
        )
    else:
        # Cas nominal : résumé d'état pour le LLM (pas toute la liste evidence)
        evidence_summary = []
        for e in state.get("evidence", [])[:5]:
            if e.get("source") == "manual":
                evidence_summary.append(f"WP {e.get('wp')} p.{e.get('page')}: {e.get('text', '')[:100]}")
            elif e.get("source") == "incidents":
                evidence_summary.append(f"Incident {e.get('incident_id')} ({e.get('date')}): {e.get('cause', 'n/a')}")
            elif e.get("source") == "asset_stats":
                evidence_summary.append(f"Stats: MTBF={e.get('mtbf_days')}d, MTTR={e.get('mttr_hours')}h")

        response = get_llm().invoke([
            SystemMessage(content=RESPOND_PROMPT.format(
                asset_id=state.get("asset_id") or "unknown",
                symptom=state.get("symptom") or "unknown",
                diagnosis_status=state.get("diagnosis_status") or "unknown",
                hypotheses=state.get("hypotheses") or [],
                plan=state.get("plan") or [],
                evidence="; ".join(evidence_summary) if evidence_summary else "none",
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
    if state.get("escalation_reason"):
        return "handoff_to_expert"
    return {
        "approve": "create_work_order",
        "edit": "validate",
        "reject": "planner",
    }.get(state.get("approval"), "respond")


def route_work_order(state: AgentState) -> str:
    return "respond"


def route_handoff(state: AgentState) -> str:
    return "respond"
