"""All 10 nodes of the agent (Person 3).

intake → diagnose_agent → diagnose_tools → planner → executor → validate
→ human_approval → create_work_order → respond
              ↘ handoff_to_expert → respond
"""

from __future__ import annotations

import json
import re
import uuid
from typing import Any

from langchain_core.messages import HumanMessage, AIMessage, SystemMessage, ToolMessage
from langchain_ollama import ChatOllama
from langgraph.types import interrupt

from industrial_maintenance_assistant.config import (
    LLM_MODEL, MAX_TOOL_CALLS, MAX_REVISIONS, OLLAMA_BASE_URL,
    WORK_ORDERS_DIR, SYMPTOM_MATCH_THRESHOLD, SYMPTOM_CANDIDATES
)
from industrial_maintenance_assistant.agent.state import AgentState
from industrial_maintenance_assistant.agent.tools import get_tools
from industrial_maintenance_assistant.agent.prompts import (
    INTAKE_PROMPT, INTAKE_WITH_CANDIDATES_PROMPT, DIAGNOSE_PROMPT,
    PLANNER_PROMPT, RESPOND_PROMPT
)

llm = ChatOllama(base_url=OLLAMA_BASE_URL, model=LLM_MODEL, temperature=0.1)
WORK_ORDERS_DIR.mkdir(parents=True, exist_ok=True)


def _parse_json(text: str) -> dict[str, Any]:
    """Parse LLM output as JSON, handling code blocks and Qwen3 </think> blocks."""
    text = text.strip()

    # Remove Qwen3 <think> ... </think> blocks
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL)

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
# Node 1: intake
# ---------------------------------------------------------------------------
async def intake(state: AgentState) -> AgentState:
    request = state.get("request", "")

    from data_tools.tools import match_symptom, get_asset

    # Get top-3 symptom candidates from embeddings layer
    candidates = match_symptom(request, k=SYMPTOM_CANDIDATES)
    state["candidates"] = candidates

    # If no candidates at all → handoff to expert (§6.4)
    if not candidates:
        state["symptom"] = request
        state["symptom_id"] = None
        state["asset_id"], state["equipment"] = None, None
        state["_next"] = "handoff_to_expert"
        state["tool_calls_count"] = 0
        state["messages"] = state.get("messages", []) + [HumanMessage(content=request)]
        return state

    # Let the LLM pick one candidate from the top-3 (§6.4)
    candidates_str = "\n".join(
        f"- symptom_id {c['symptom_id']}: {c['symptom']} (similarity: {c['similarity']})"
        for c in candidates
    )
    response = await llm.ainvoke([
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
    else:
        state["asset_id"], state["equipment"] = None, None

    state["tool_calls_count"] = 0
    state["messages"] = state.get("messages", []) + [HumanMessage(content=request)]
    state["_next"] = "diagnose_agent" if state.get("asset_id") else "handoff_to_expert"

    return state


# ---------------------------------------------------------------------------
# Node 2: diagnose_agent (LLM with tools - ReAct)
# ---------------------------------------------------------------------------
async def diagnose_agent(state: AgentState) -> AgentState:
    asset_id = state.get("asset_id") or "unknown"
    equipment = state.get("equipment") or "unknown"
    symptom = state.get("symptom") or ""
    symptom_id = state.get("symptom_id")

    llm_with_tools = llm.bind_tools(get_tools())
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
        state["_next"] = "diagnose_tools"
    else:
        try:
            parsed = _parse_json(response.content)
        except Exception:
            parsed = {"hypotheses": [], "diagnosis_status": "uncertain", "needs_more_tools": False}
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
            results.append(ToolMessage(
                tool_call_id=tc["id"],
                content=str(result)
            ))
        except Exception as e:
            results.append(ToolMessage(
                tool_call_id=tc["id"],
                content=f"Error: {e!s}"
            ))

    state["messages"] = state.get("messages", []) + results
    state["_next"] = "diagnose_agent"
    return state


# ---------------------------------------------------------------------------
# Node 4: planner
# ---------------------------------------------------------------------------
async def planner(state: AgentState) -> AgentState:
    asset_id = state.get("asset_id", "unknown")
    equipment = state.get("equipment", "unknown")
    symptom = state.get("symptom", "")
    hypotheses = state.get("hypotheses", [])

    # Initialize revision_count only on first pass (not on re-planning loops)
    if "revision_count" not in state or state["revision_count"] == 0:
        state["revision_count"] = 0

    prompt = PLANNER_PROMPT.format(
        asset_id=asset_id,
        equipment=equipment,
        symptom=symptom,
        hypotheses=hypotheses if hypotheses else "[]"
    )

    response = await llm.ainvoke([
        SystemMessage(content=prompt),
    ])
    try:
        parsed = _parse_json(response.content)
    except Exception:
        parsed = {"plan": []}

    # The prompt asks for {"plan": [...]}, not a bare list
    if isinstance(parsed, list):
        parsed = {"plan": parsed}

    state["plan"] = parsed.get("plan", [])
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
    for i, step in enumerate(state.get("plan", [])):
        if not step.get("wp"):
            errors.append(f"Step {i+1}: missing WP")
        if not step.get("page"):
            errors.append(f"Step {i+1}: missing page")

    state["validation_errors"] = errors
    rv = state.get("revision_count", 0)

    if errors:
        if rv < MAX_REVISIONS:
            # Increment revision and re-plan
            state["revision_count"] = rv + 1
            state["_next"] = "planner"
        else:
            # Max revisions reached → handoff to expert
            state["_next"] = "handoff_to_expert"
    else:
        state["_next"] = "human_approval"
    return state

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

    state["approval"] = decision.get("decision")
    if state["approval"] == "approve":
        state["_next"] = "create_work_order"
    elif state["approval"] == "edit":
        state["plan"] = decision.get("edits", state.get("plan", []))
        state["_next"] = "validate"
    else:
        state["_next"] = "respond"
    return state


# ---------------------------------------------------------------------------
# Node 8: create_work_order
# ---------------------------------------------------------------------------
async def create_work_order(state: AgentState) -> AgentState:
    wo_id = f"WO-{uuid.uuid4().hex[:8].upper()}"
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
    state["escalation_reason"] = state.get("escalation_reason") or "No sufficient evidence found"
    state["_next"] = "respond"
    return state


# ---------------------------------------------------------------------------
# Node 10: respond
# ---------------------------------------------------------------------------
async def respond(state: AgentState) -> AgentState:
    response = await llm.ainvoke([
        SystemMessage(content=RESPOND_PROMPT.format(
            asset_id=state.get("asset_id") or "unknown",
            symptom=state.get("symptom") or "unknown",
            diagnosis_status=state.get("diagnosis_status") or "unknown",
            hypotheses=state.get("hypotheses") or [],
            plan=state.get("plan") or [],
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
