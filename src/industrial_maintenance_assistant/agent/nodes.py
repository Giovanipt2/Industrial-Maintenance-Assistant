"""All 10 nodes of the agent (Person 3).

intake → diagnose_agent → diagnose_tools → planner → executor → validate
→ human_approval → create_work_order → respond
              ↘ handoff_to_expert → respond
"""

from __future__ import annotations

import asyncio
import json
import re
import uuid
from pathlib import Path
from typing import Any

from langchain_core.messages import HumanMessage, AIMessage, SystemMessage, ToolMessage
from langchain_ollama import ChatOllama
from langgraph.types import interrupt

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
    """Lazy LLM instantiation to avoid side effects at import time."""
    global _llm
    if _llm is None:
        _llm = ChatOllama(
            base_url=OLLAMA_BASE_URL,
            model=LLM_MODEL,
            temperature=OLLAMA_TEMPERATURE,
            num_ctx=OLLAMA_NUM_CTX,
        )
    return _llm


# Fault table reference for validation (écart 6: vérifier que (wp, page) existe)
_FAULTS_DF = None
_VALID_WP_PAGE = None


def _get_valid_wp_page():
    """Lazy load of fault table reference."""
    global _FAULTS_DF, _VALID_WP_PAGE
    if _VALID_WP_PAGE is None:
        try:
            from data_tools.tools import load_faults
            _FAULTS_DF = load_faults()
            _VALID_WP_PAGE = set(zip(_FAULTS_DF["wp"].astype(str), _FAULTS_DF["page"].astype(int)))
        except Exception:
            _VALID_WP_PAGE = set()
    return _VALID_WP_PAGE


def _serialize_tool_result(result: Any) -> str:
    """Sérialise un résultat d'outil en JSON pour éviter les repr Python."""
    return json.dumps(result, default=str, ensure_ascii=False)


def _truncate_text(text: str, max_chars: int = 2000) -> str:
    """Tronque un texte pour éviter de saturer le contexte Ollama."""
    if len(text) <= max_chars:
        return text
    return text[:max_chars] + f"... [truncated, {len(text) - max_chars} more chars]"

# ---------------------------------------------------------------------------
# Node 1: intake
# ---------------------------------------------------------------------------
async def intake(state: AgentState) -> AgentState:
    request = state.get("request", "")

    from data_tools.tools import match_symptom, get_asset

    # Get top-3 symptom candidates from embeddings layer (called in CODE, not LLM tool)
    candidates = match_symptom(request, k=SYMPTOM_CANDIDATES)
    state["candidates"] = candidates

    # If no candidates at all → handoff to expert (§6.4)
    if not candidates:
        state["symptom"] = request
        state["symptom_id"] = None
        state["asset_id"], state["equipment"] = None, None
        state["escalation_reason"] = "Symptom not in the manual: no match_symptom candidate above threshold"
        state["_next"] = "handoff_to_expert"
        state["tool_calls_count"] = 0
        state["messages"] = state.get("messages", []) + [HumanMessage(content=request)]
        return state

    # Let the LLM pick one candidate from the top-3 (§6.4)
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
        parsed = _parse_json(response.content)
        chosen = parsed.get("symptom_id")
        if chosen == "none" or chosen is None:
            state["symptom_id"] = None
            state["escalation_reason"] = "LLM rejected all symptom candidates (answered 'none')"
            state["_next"] = "handoff_to_expert"
            state["tool_calls_count"] = 0
            state["messages"] = state.get("messages", []) + [HumanMessage(content=request)]
            return state
        else:
            state["symptom_id"] = int(chosen)
    except Exception:
        # Fallback: use the top candidate
        state["symptom_id"] = candidates[0]["symptom_id"]

    state["symptom"] = request
    state["context"] = ""

    # Extract asset_id from request if mentioned
    asset_match = re.search(r'GEN[-\s#]*(\d+)', request, re.I)
    if asset_match:
        asset_id = f"GEN-{int(asset_match.group(1)):02d}"
        asset = get_asset(asset_id)
        if asset:
            state["asset_id"] = asset_id
            state["equipment"] = asset["model"]
        else:
            state["asset_id"], state["equipment"] = None, None
            state["escalation_reason"] = f"Unknown asset_id: {asset_id}"
            state["_next"] = "handoff_to_expert"
            state["tool_calls_count"] = 0
            state["messages"] = state.get("messages", []) + [HumanMessage(content=request)]
            return state
    else:
        state["asset_id"], state["equipment"] = None, None
        state["escalation_reason"] = "No asset_id mentioned in request"
        state["_next"] = "handoff_to_expert"
        state["tool_calls_count"] = 0
        state["messages"] = state.get("messages", []) + [HumanMessage(content=request)]
        return state

    state["tool_calls_count"] = 0
    state["messages"] = state.get("messages", []) + [HumanMessage(content=request)]
    state["_next"] = "diagnose_agent"
    state["escalation_reason"] = None
    return state


# ---------------------------------------------------------------------------
# Node 2: diagnose_agent (LLM with tools - ReAct)
# ---------------------------------------------------------------------------
async def diagnose_agent(state: AgentState) -> AgentState:
    asset_id = state.get("asset_id") or "unknown"
    equipment = state.get("equipment") or "unknown"
    symptom = state.get("symptom") or ""
    symptom_id = state.get("symptom_id")

    # Écart 3: Contrôler la limite d'appels AVANT le routage
    if state.get("tool_calls_count", 0) >= MAX_TOOL_CALLS:
        state["escalation_reason"] = f"Max tool calls ({MAX_TOOL_CALLS}) reached without confirmed diagnosis"
        state["_next"] = "handoff_to_expert"
        return state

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

    state["messages"] = state.get("messages", []) + [response]
    state["tool_calls_count"] = state.get("tool_calls_count", 0) + 1

    if hasattr(response, "tool_calls") and response.tool_calls:
        # If the LLM wants to call tools, go to diagnose_tools
        # But check limit again after incrementing
        if state["tool_calls_count"] >= MAX_TOOL_CALLS:
            state["escalation_reason"] = f"Max tool calls ({MAX_TOOL_CALLS}) reached"
            state["_next"] = "handoff_to_expert"
        else:
            state["_next"] = "diagnose_tools"
    else:
        # LLM returned text (hypotheses) - try to parse JSON
        # Écart 4: Invalid JSON → retry, then handoff
        try:
            parsed = _parse_json(response.content)
        except Exception:
            # One retry with the parser error
            retry_response = await get_llm().ainvoke([
                SystemMessage(content=DIAGNOSE_PROMPT.format(
                    asset_id=asset_id,
                    equipment=equipment,
                    symptom=symptom,
                    symptom_id=symptom_id if symptom_id is not None else "not yet determined",
                    max_tool_calls=MAX_TOOL_CALLS
                )),
                HumanMessage(content="Your previous response was not valid JSON. "
                                   "Please return a valid JSON object with hypotheses, "
                                   "diagnosis_status and needs_more_tools fields."),
            ])
            state["messages"] = state.get("messages", []) + [retry_response]
            state["tool_calls_count"] = state.get("tool_calls_count", 0) + 1
            try:
                parsed = _parse_json(retry_response.content)
            except Exception:
                state["escalation_reason"] = "Invalid structured output after retry"
                state["_next"] = "handoff_to_expert"
                return state

        state["hypotheses"] = parsed.get("hypotheses", [])
        state["diagnosis_status"] = parsed.get("diagnosis_status", "uncertain")
        needs_more = parsed.get("needs_more_tools", False)
        state["_next"] = "planner" if (not needs_more or
               state["tool_calls_count"] >= MAX_TOOL_CALLS) else "diagnose_tools"

    return state

# ---------------------------------------------------------------------------
# Node 3: diagnose_tools
# ---------------------------------------------------------------------------
async def diagnose_tools(state: AgentState) -> AgentState:
    tools = {t.name: t for t in get_tools()}
    message = state["messages"][-1]

    if not (isinstance(message, AIMessage) and getattr(message, "tool_calls", None)):
        state["_next"] = "diagnose_agent"
        return state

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
            # Appel asynchrone pour ne pas bloquer la boucle asyncio
            result = await tool.ainvoke(tc.get("args", {}))
            # Écart 10: Sérialisation JSON au lieu de str(result)
            content = _serialize_tool_result(result)
            # Tronquer pour éviter de saturer le contexte Ollama
            content = _truncate_text(content, max_chars=3000)
            results.append(ToolMessage(
                tool_call_id=tc["id"],
                content=content
            ))

            # Écart 2: Fill evidence from tool results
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

    state["messages"] = state.get("messages", []) + results

    # Merge new evidence with existing
    existing_evidence = state.get("evidence", [])
    state["evidence"] = existing_evidence + evidence_entries
    state["_next"] = "diagnose_agent"
    return state


# ---------------------------------------------------------------------------
# Node 4: planner
# ---------------------------------------------------------------------------
async def planner(state: AgentState) -> AgentState:
    asset_id = state.get("asset_id", "unknown")
    equipment = state.get("equipment", "unknown")
    symptom = state.get("symptom", "")
    symptom_id = state.get("symptom_id")
    hypotheses = state.get("hypotheses", [])

    # Initialize revision_count only on first pass (not on re-planning loops)
    if "revision_count" not in state or state["revision_count"] == 0:
        state["revision_count"] = 0

    # Écart 8: Build steps from lookup_fault_table in CODE, LLM only orders/prioritizes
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

    # LLM prompt now receives the real steps and just needs to validate/order them
    prompt = PLANNER_PROMPT.format(
        asset_id=asset_id,
        equipment=equipment,
        symptom=symptom,
        hypotheses=hypotheses if hypotheses else "[]",
        plan_steps=plan_steps,
    )

    response = await get_llm().ainvoke([
        SystemMessage(content=prompt),
    ])
    try:
        parsed = _parse_json(response.content)
    except Exception:
        parsed = {"plan": plan_steps}  # Fallback to code-built steps

    # The prompt asks for {"plan": [...]}, not a bare list
    if isinstance(parsed, list):
        parsed = {"plan": parsed}

    llm_plan = parsed.get("plan", plan_steps)

    # Merge: use LLM's ordering but keep code-built wp/page/parts from fault table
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

    state["plan"] = final_plan
    state["current_step"] = 0
    state["validation_errors"] = []
    # revision_count is NOT reset here — it persists across re-planning loops
    state["messages"] = state.get("messages", []) + [response]
    state["_next"] = "executor"
    return state


# ---------------------------------------------------------------------------
# Node 5: executor
# ---------------------------------------------------------------------------
async def executor(state: AgentState) -> AgentState:
    plan = state.get("plan", [])
    step_idx = state.get("current_step", 0)

    if step_idx >= len(plan):
        state["_next"] = "validate"
        return state

    step = plan[step_idx]
    from data_tools.tools import check_parts, asset_stats
    parts = step.get("parts", [])
    step["parts_status"] = check_parts(parts) if parts else []
    step["all_parts_in_stock"] = all(p.get("in_stock") for p in step.get("parts_status", []))
    if state.get("asset_id"):
        step["estimated_mttr_h"] = asset_stats(state["asset_id"]).get("mttr_hours") or 0

    state["current_step"] = step_idx + 1
    state["_next"] = "executor" if state["current_step"] < len(plan) else "validate"
    return state


# ---------------------------------------------------------------------------
# Node 6: validate
# ---------------------------------------------------------------------------
async def validate(state: AgentState) -> AgentState:
    errors = []

    # Écart 5: Plan vide
    plan = state.get("plan", [])
    if not plan:
        errors.append("Plan vide: aucune étape définie")

    valid_wp_page = _get_valid_wp_page()
    for i, step in enumerate(plan):
        # Écart 6: Vérifier que le couple (wp, page) existe dans faults.csv
        wp = step.get("wp", "")
        page = step.get("page", 0)
        if not wp:
            errors.append(f"Step {i+1}: missing WP")
        elif (str(wp), int(page)) not in valid_wp_page:
            errors.append(f"Step {i+1}: invalid (wp={wp}, page={page}) not in faults.csv")
        if not page:
            errors.append(f"Step {i+1}: missing page")

        # Écart 6: Vérifier que les parts sont vérifiées
        parts_status = step.get("parts_status", [])
        if not parts_status and step.get("parts"):
            errors.append(f"Step {i+1}: parts not checked ({step.get('parts')})")

        # Écart 6: Vérifier que les warnings sont repris
        if not step.get("safety_warnings") and step.get("test_or_inspection"):
            errors.append(f"Step {i+1}: missing safety warnings")

    state["validation_errors"] = errors
    rv = state.get("revision_count", 0)

    if errors:
        if rv < MAX_REVISIONS:
            # Increment revision and re-plan
            state["revision_count"] = rv + 1
            state["_next"] = "planner"
        else:
            # Max revisions reached → handoff to expert
            state["escalation_reason"] = f"Plan invalid after {MAX_REVISIONS} revisions: {'; '.join(errors)}"
            state["_next"] = "handoff_to_expert"
    else:
        state["_next"] = "human_approval"
    return state

def _parse_json(text: str) -> dict[str, Any]:
    """Parse LLM output as JSON, handling code blocks and Qwen3 ###### blocks."""
    text = text.strip()

    # Remove Qwen3 ###### ... ###### blocks
    text = re.sub(r"######.*?######", "", text, flags=re.DOTALL)

    # Extract JSON from markdown code blocks
    if "```json" in text:
        text = text.split("```json")[1].split("```")[0]
    elif "```" in text:
        parts = text.split("```")
        for part in parts:
            part = part.strip()
            if part.startswith("{") or part.startswith("["):
                text = part
                break

    # Find first { or [ and last } or ]
    start = text.find("{")
    start_list = text.find("[")
    if start == -1 and start_list == -1:
        raise ValueError(f"No JSON object or array found in: {text[:100]}")
    if start == -1:
        start = start_list
    elif start_list != -1 and start_list < start:
        start = start_list

    end = text.rfind("}")
    end_list = text.rfind("]")
    if end == -1 and end_list == -1:
        raise ValueError(f"No closing brace/bracket found in: {text[:100]}")
    if end == -1:
        end = end_list
    elif end_list != -1 and end_list > end:
        end = end_list

    text = text[start:end + 1]
    return json.loads(text)


# ---------------------------------------------------------------------------
# Node 7: human_approval
# ---------------------------------------------------------------------------
async def human_approval(state: AgentState) -> AgentState:
    decision = interrupt({
        "asset_id": state.get("asset_id"),
        "symptom": state.get("symptom"),
        "plan": state.get("plan"),
        "message": "Approve before creating work order?"
    })

    decision_value = decision.get("decision")
    state["approval"] = decision_value

    # Écart 1: reject → planner avec le commentaire ; seul cancel → respond
    if decision_value == "approve":
        state["_next"] = "create_work_order"
    elif decision_value == "reject":
        # Reject → go back to planner with the comment
        comment = decision.get("comment", "")
        state["revision_count"] = state.get("revision_count", 0) + 1
        state["_next"] = "planner"
        # Store the comment so planner can use it
        state["_rejection_comment"] = comment
    elif decision_value == "edit":
        state["plan"] = decision.get("edits", state.get("plan", []))
        state["_next"] = "validate"
    else:
        # cancel or anything else → respond (no work order)
        state["_next"] = "respond"
    return state


# ---------------------------------------------------------------------------
# Node 8: create_work_order
# ---------------------------------------------------------------------------
async def create_work_order(state: AgentState) -> AgentState:
    # Écart 11: Refuser si approval != "approve"
    if state.get("approval") != "approve":
        state["escalation_reason"] = "Work order creation refused: approval not granted"
        state["_next"] = "respond"
        return state

    # Écart 10: WO-0001… séquentiel depuis le max existant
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
    state["work_order_id"] = wo_id

    content = f"# Work Order {wo_id}\n\n"
    content += f"**Asset:** {state.get('asset_id')}\n"
    content += f"**Symptom:** {state.get('symptom')}\n"
    content += f"**Plan:**\n"
    for i, step in enumerate(state.get("plan", []), 1):
        content += f"{i}. {step.get('action')} [{step.get('wp')} p.{step.get('page')}]\n"

    (WORK_ORDERS_DIR / f"{wo_id}.md").write_text(content, encoding="utf-8")
    state["_next"] = "respond"
    return state


# ---------------------------------------------------------------------------
# Node 9: handoff_to_expert
# ---------------------------------------------------------------------------
async def handoff_to_expert(state: AgentState) -> AgentState:
    # Écart 7: Chaque nœud définit sa propre raison
    if not state.get("escalation_reason"):
        state["escalation_reason"] = "No sufficient evidence found"
    state["_next"] = "respond"
    return state


# ---------------------------------------------------------------------------
# Node 10: respond
# ---------------------------------------------------------------------------
async def respond(state: AgentState) -> AgentState:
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
    state["final_answer"] = response.content
    state["messages"] = state.get("messages", []) + [response]
    state["_next"] = "__end__"
    return state


# ---------------------------------------------------------------------------
# Routing functions
# ---------------------------------------------------------------------------
def route_intake(state: AgentState) -> str:
    """Route after intake: diagnose if asset + symptom found, else handoff."""
    if state.get("asset_id") and state.get("symptom_id") is not None:
        return "diagnose_agent"
    return "handoff_to_expert"


def route_diagnose(state: AgentState) -> str:
    return state.get("_next", "diagnose_agent")


def route_planner(state: AgentState) -> str:
    return state.get("_next", "executor")


def route_executor(state: AgentState) -> str:
    return state.get("_next", "validate")


def route_validate(state: AgentState) -> str:
    return state.get("_next", "human_approval")


def route_approval(state: AgentState) -> str:
    return state.get("_next", "respond")


def route_work_order(state: AgentState) -> str:
    return "respond"


def route_handoff(state: AgentState) -> str:
    return "respond"


def route_end(state: AgentState) -> str:
    return "__end__"
