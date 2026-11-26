"""LangGraph nodes for the agent (Person 3).

Implements all 10 nodes:
intake → diagnose_agent → diagnose_tools → planner → executor → validate
→ human_approval → create_work_order → respond
                    ↘ handoff_to_expert → respond
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

from langchain_core.messages import HumanMessage, AIMessage, SystemMessage, ToolMessage
from langchain_ollama import ChatOllama
from langgraph.types import interrupt, Command
from langgraph.prebuilt import ToolNode
from langchain_core.tools import BaseTool

from industrial_maintenance_assistant.config import settings, WORK_ORDERS_DIR
from industrial_maintenance_assistant.agent.state import AgentState
from industrial_maintenance_assistant.agent.prompts import (
    intake_prompt, diagnose_prompt, planner_prompt, respond_prompt,
)
from industrial_maintenance_assistant.agent.mcp_client import mcp_manager, _get_direct_tools

WORK_ORDERS_DIR.mkdir(parents=True, exist_ok=True)

# ---------------------------------------------------------------------------
# LLM
# ---------------------------------------------------------------------------
llm = ChatOllama(
    base_url=settings.ollama_base_url,
    model=settings.model_name,
    temperature=settings.temperature,
)


def _parse_json_from_llm(text: str) -> dict[str, Any]:
    text = text.strip()
    if text.startswith("```json"):
        text = text[7:]
    if text.startswith("```"):
        text = text[3:]
    if text.endswith("```"):
        text = text[:-3]
    return json.loads(text.strip())


# ---------------------------------------------------------------------------
# Node 1: intake
# ---------------------------------------------------------------------------
async def intake(state: AgentState) -> AgentState:
    request = state.get("request", "")
    prompt = intake_prompt(request)
    response = await llm.ainvoke([SystemMessage(content=prompt)])
    try:
        parsed = _parse_json_from_llm(response.content)
    except Exception:
        parsed = {"asset_id": None, "symptom": request, "context": ""}

    from src.data_tools.tools import match_symptom
    symptom_text = parsed.get("symptom", request)
    symptom_id, _similarity = match_symptom(symptom_text)

    state["messages"] = state.get("messages", []) + [HumanMessage(content=request)]
    state["asset_id"] = parsed.get("asset_id")
    state["symptom"] = symptom_text
    state["symptom_id"] = symptom_id
    state["context"] = parsed.get("context", "")
    state["tool_calls_count"] = 0

    if state["asset_id"]:
        from src.data_tools.tools import get_asset
        asset = get_asset(state["asset_id"])
        if asset:
            state["equipment"] = asset.get("model")
        else:
            state["asset_id"] = None
            state["equipment"] = None

    return state


# ---------------------------------------------------------------------------
# Node 2: diagnose_agent
# ---------------------------------------------------------------------------
async def diagnose_agent(state: AgentState) -> AgentState:
    asset_id = state.get("asset_id") or "unknown"
    equipment = state.get("equipment") or "unknown"
    symptom = state.get("symptom") or ""

    prompt = diagnose_prompt(asset_id, equipment, symptom)
    tools = mcp_manager.tools + _get_direct_tools()
    llm_with_tools = llm.bind_tools(tools)

    messages = [SystemMessage(content=prompt)]
    if state.get("messages"):
        messages.extend(state["messages"][-5:])

    response = await llm_with_tools.ainvoke(messages)
    state["messages"] = state.get("messages", []) + [response]
    state["tool_calls_count"] = state.get("tool_calls_count", 0) + 1

    if hasattr(response, "tool_calls") and response.tool_calls:
        state["_next"] = "diagnose_tools"
    else:
        try:
            parsed = _parse_json_from_llm(response.content)
        except Exception:
            parsed = {"hypotheses": [], "diagnosis_status": "uncertain", "needs_more_tools": False}

        state["hypotheses"] = parsed.get("hypotheses", [])
        state["diagnosis_status"] = parsed.get("diagnosis_status", "uncertain")

        if parsed.get("needs_more_tools") and state["tool_calls_count"] < settings.max_tool_calls:
            state["_next"] = "diagnose_tools"
        elif state.get("diagnosis_status") == "no_evidence":
            state["_next"] = "handoff_to_expert"
        else:
            state["_next"] = "planner"

    return state


# ---------------------------------------------------------------------------
# Node 3: diagnose_tools
# ---------------------------------------------------------------------------
class DiagnoseToolsNode(ToolNode):
    async def __call__(self, state: AgentState) -> AgentState:
        messages = state.get("messages", [])
        last_ai = None
        for m in reversed(messages):
            if isinstance(m, AIMessage) and getattr(m, "tool_calls", None):
                last_ai = m
                break

        if last_ai is None:
            state["_next"] = "diagnose_agent"
            return state

        tool_results = []
        for tool_call in last_ai.tool_calls:
            tool_name = tool_call["name"]
            tool_args = tool_call.get("args", {})
            tool_id = tool_call.get("id", str(uuid.uuid4()))

            tool_fn = None
            for t in (mcp_manager.tools + _get_direct_tools()):
                if t.name == tool_name:
                    tool_fn = t
                    break

            if tool_fn is None:
                tool_results.append({
                    "tool_call_id": tool_id,
                    "output": f"Error: tool '{tool_name}' not found",
                })
                continue

            try:
                if hasattr(tool_fn, "ainvoke"):
                    result = await tool_fn.ainvoke(tool_args)
                else:
                    result = tool_fn.invoke(tool_args)
                tool_results.append({
                    "tool_call_id": tool_id,
                    "output": result,
                })
            except Exception as e:
                tool_results.append({
                    "tool_call_id": tool_id,
                    "output": f"Error: {e!s}",
                })

        for tr in tool_results:
            messages.append(
                ToolMessage(content=str(tr["output"]), tool_call_id=tr["tool_call_id"])
            )

        state["messages"] = messages
        state["_next"] = "diagnose_agent"
        return state




# ---------------------------------------------------------------------------
# Node 4: planner
# ---------------------------------------------------------------------------
async def planner(state: AgentState) -> AgentState:
    asset_id = state.get("asset_id") or "unknown"
    equipment = state.get("equipment") or "unknown"
    symptom = state.get("symptom") or ""
    diagnosis = state.get("diagnosis_status") or "uncertain"
    evidence = state.get("evidence", [])

    prompt = planner_prompt(asset_id, equipment, symptom, diagnosis, evidence)
    response = await llm.ainvoke([SystemMessage(content=prompt)])

    try:
        parsed = _parse_json_from_llm(response.content)
    except Exception:
        parsed = {"plan": []}

    state["plan"] = parsed.get("plan", [])
    state["current_step"] = 0
    state["validation_errors"] = []
    state["revision_count"] = 0
    state["messages"] = state.get("messages", []) + [response]
    state["_next"] = "executor"
    return state


# ---------------------------------------------------------------------------
# Node 5: executor
# ---------------------------------------------------------------------------
async def executor(state: AgentState) -> AgentState:
    plan = state.get("plan", [])
    current_step = state.get("current_step", 0)

    if current_step >= len(plan):
        state["_next"] = "validate"
        return state

    step = plan[current_step]
    parts = step.get("parts", [])

    from src.data_tools.tools import check_parts
    parts_status = check_parts(parts) if parts else []
    step["parts_status"] = parts_status
    step["all_parts_available"] = all(p.get("in_stock", False) for p in parts_status)

    asset_id = state.get("asset_id")
    if asset_id:
        from src.data_tools.tools import asset_stats
        stats = asset_stats(asset_id)
        step["estimated_mttr_hours"] = stats.get("mttr_hours", 0)

    state["current_step"] = current_step + 1
    state["_next"] = "executor"
    return state


# ---------------------------------------------------------------------------
# Node 6: validate
# ---------------------------------------------------------------------------
async def validate(state: AgentState) -> AgentState:
    plan = state.get("plan", [])
    revision_count = state.get("revision_count", 0)
    validation_errors = []

    for i, step in enumerate(plan):
        if not step.get("wp"):
            validation_errors.append(f"Step {i+1}: missing WP reference")
        if not step.get("page"):
            validation_errors.append(f"Step {i+1}: missing page reference")
        if not step.get("corrective_action"):
            validation_errors.append(f"Step {i+1}: missing corrective action")

    state["validation_errors"] = validation_errors

    if validation_errors and revision_count < settings.max_revisions:
        state["revision_count"] = revision_count + 1
        state["_next"] = "planner"
    elif validation_errors:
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
        "hypotheses": state.get("hypotheses"),
        "message": "Supervisor approval required before creating work order.",
    })

    state["approval"] = decision.get("decision")
    state["_approval_comment"] = decision.get("comment", "")
    state["_approver"] = decision.get("approver", "supervisor")

    if state["approval"] == "approve":
        state["_next"] = "create_work_order"
    elif state["approval"] == "edit":
        state["plan"] = decision.get("edits", state.get("plan", []))
        state["revision_count"] = 0
        state["_next"] = "validate"
    elif state["approval"] == "reject":
        state["_next"] = "planner"
    else:
        state["_next"] = "respond"

    return state


# ---------------------------------------------------------------------------
# Node 8: create_work_order
# ---------------------------------------------------------------------------
async def create_work_order(state: AgentState) -> AgentState:
    asset_id = state.get("asset_id", "unknown")
    symptom = state.get("symptom", "")
    plan = state.get("plan", [])
    comment = state.get("_approval_comment", "")
    approver = state.get("_approver", "supervisor")

    wo_id = f"WO-{uuid.uuid4().hex[:8].upper()}"
    state["work_order_id"] = wo_id

    wo_lines = [
        f"# Work Order {wo_id}",
        f"",
        f"**Asset:** {asset_id}",
        f"**Symptom:** {symptom}",
        f"**Approved by:** {approver}",
        f"**Comment:** {comment}",
        f"**Date:** {datetime.now().isoformat()}",
        f"",
        f"## Intervention Plan",
        f"",
    ]
    for i, step in enumerate(plan, 1):
        wo_lines.append(f"### Step {i}: {step.get('action', '')}")
        wo_lines.append(f"- Test/Inspection: {step.get('test_or_inspection', '')}")
        wo_lines.append(f"- Corrective Action: {step.get('corrective_action', '')}")
        wo_lines.append(f"- Reference: {step.get('wp', '')} p.{step.get('page', '')}")
        wo_lines.append(f"- Parts: {', '.join(step.get('parts', []))}")
        if step.get("safety_warning"):
            wo_lines.append(f"- Safety: {step['safety_warning']}")
        wo_lines.append("")

    wo_path = WORK_ORDERS_DIR / f"{wo_id}.md"
    wo_path.write_text("\n".join(wo_lines), encoding="utf-8")

    state["messages"] = state.get("messages", []) + [
        AIMessage(content=f"Work order {wo_id} created and saved to {wo_path}")
    ]
    state["_next"] = "respond"
    return state


# ---------------------------------------------------------------------------
# Node 9: handoff_to_expert
# ---------------------------------------------------------------------------
async def handoff_to_expert(state: AgentState) -> AgentState:
    reason = state.get("escalation_reason") or \
        "No sufficient evidence found to proceed with intervention."
    state["escalation_reason"] = reason
    state["approval"] = "escalated"
    state["_next"] = "respond"
    return state


# ---------------------------------------------------------------------------
# Node 10: respond
# ---------------------------------------------------------------------------
async def respond(state: AgentState) -> AgentState:
    request = state.get("request", "")
    asset_id = state.get("asset_id") or "unknown"
    diagnosis_status = state.get("diagnosis_status") or "uncertain"
    hypotheses = state.get("hypotheses", [])
    plan = state.get("plan", [])
    approval = state.get("approval") or "pending"
    wo_id = state.get("work_order_id") or "none"
    escalation = state.get("escalation_reason") or ""

    prompt = respond_prompt(request, asset_id, diagnosis_status,
                            hypotheses, plan, approval, wo_id, escalation)
    response = await llm.ainvoke([SystemMessage(content=prompt)])
    state["final_answer"] = response.content
    state["messages"] = state.get("messages", []) + [response]
    state["_next"] = "__end__"
    return state


# ---------------------------------------------------------------------------
# Routing functions
# ---------------------------------------------------------------------------
def route_after_intake(state: AgentState) -> str:
    if state.get("asset_id") is None:
        return "handoff_to_expert"
    return "diagnose_agent"


def route_after_diagnose(state: AgentState) -> str:
    return state.get("_next", "diagnose_agent")


def route_after_diagnose_tools(state: AgentState) -> str:
    return state.get("_next", "diagnose_agent")


def route_after_planner(state: AgentState) -> str:
    return state.get("_next", "executor")


def route_after_executor(state: AgentState) -> str:
    return state.get("_next", "validate")


def route_after_validate(state: AgentState) -> str:
    return state.get("_next", "human_approval")


def route_after_approval(state: AgentState) -> str:
    return state.get("_next", "respond")


def route_after_work_order(state: AgentState) -> str:
    return state.get("_next", "respond")


def route_after_handoff(state: AgentState) -> str:
    return state.get("_next", "respond")


def route_after_respond(state: AgentState) -> str:
    return "__end__"


# ---------------------------------------------------------------------------
# Node 3: diagnose_tools
# ---------------------------------------------------------------------------
async def diagnose_tools(state: AgentState) -> AgentState:
    messages = state.get("messages", [])
    last_ai = None
    for m in reversed(messages):
        if isinstance(m, AIMessage) and getattr(m, "tool_calls", None):
            last_ai = m
            break

    if last_ai is None:
        state["_next"] = "diagnose_agent"
        return state

    available_tools = {t.name: t for t in (mcp_manager.tools + _get_direct_tools())}
    tool_results = []

    for tool_call in last_ai.tool_calls:
        tool_name = tool_call["name"]
        tool_args = tool_call.get("args", {})
        tool_id = tool_call.get("id", str(uuid.uuid4()))

        tool_fn = available_tools.get(tool_name)
        if tool_fn is None:
            tool_results.append({
                "tool_call_id": tool_id,
                "output": f"Error: tool '{tool_name}' not found",
            })
            continue

        try:
            if hasattr(tool_fn, "ainvoke"):
                result = await tool_fn.ainvoke(tool_args)
            else:
                result = tool_fn.invoke(tool_args)
            tool_results.append({
                "tool_call_id": tool_id,
                "output": result,
            })
        except Exception as e:
            tool_results.append({
                "tool_call_id": tool_id,
                "output": f"Error: {e!s}",
            })

    for tr in tool_results:
        messages.append(
            ToolMessage(content=str(tr["output"]), tool_call_id=tr["tool_call_id"])
        )

    state["messages"] = messages
    state["_next"] = "diagnose_agent"
    return state