"""LangGraph StateGraph for the agent (Person 3).

Wires the 10 nodes together with conditional edges, async checkpointer,
and interrupt-based human-in-the-loop.
"""

from __future__ import annotations

import aiosqlite
from langgraph.graph import StateGraph, END
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver

from industrial_maintenance_assistant.config import settings, CHECKPOINT_DB
from industrial_maintenance_assistant.agent.state import AgentState
from industrial_maintenance_assistant.agent import nodes


def build_graph() -> StateGraph:
    builder = StateGraph(AgentState)

    # --- Nodes ---
    builder.add_node("intake", nodes.intake)
    builder.add_node("diagnose_agent", nodes.diagnose_agent)
    builder.add_node("diagnose_tools", nodes.diagnose_tools)
    builder.add_node("planner", nodes.planner)
    builder.add_node("executor", nodes.executor)
    builder.add_node("validate", nodes.validate)
    builder.add_node("human_approval", nodes.human_approval)
    builder.add_node("create_work_order", nodes.create_work_order)
    builder.add_node("handoff_to_expert", nodes.handoff_to_expert)
    builder.add_node("respond", nodes.respond)

    # --- Entry point ---
    builder.set_entry_point("intake")

    # --- Edges ---
    builder.add_conditional_edges("intake", nodes.route_after_intake, {
        "diagnose_agent": "diagnose_agent",
        "handoff_to_expert": "handoff_to_expert",
    })

    builder.add_conditional_edges("diagnose_agent", nodes.route_after_diagnose, {
        "diagnose_tools": "diagnose_tools",
        "planner": "planner",
        "handoff_to_expert": "handoff_to_expert",
    })

    builder.add_conditional_edges("diagnose_tools", nodes.route_after_diagnose_tools, {
        "diagnose_agent": "diagnose_agent",
        "planner": "planner",
        "handoff_to_expert": "handoff_to_expert",
    })

    builder.add_conditional_edges("planner", nodes.route_after_planner, {
        "executor": "executor",
    })

    builder.add_conditional_edges("executor", nodes.route_after_executor, {
        "executor": "executor",
        "validate": "validate",
    })

    builder.add_conditional_edges("validate", nodes.route_after_validate, {
        "planner": "planner",
        "human_approval": "human_approval",
        "handoff_to_expert": "handoff_to_expert",
    })

    builder.add_conditional_edges("human_approval", nodes.route_after_approval, {
        "create_work_order": "create_work_order",
        "validate": "validate",
        "planner": "planner",
        "respond": "respond",
    })

    builder.add_conditional_edges("create_work_order", nodes.route_after_work_order, {
        "respond": "respond",
    })

    builder.add_conditional_edges("handoff_to_expert", nodes.route_after_handoff, {
        "respond": "respond",
    })

    builder.add_conditional_edges("respond", nodes.route_after_respond, {
        "__end__": END,
    })

    return builder


async def compile_graph():
    """Compile the graph with an async SQLite checkpointer."""
    builder = build_graph()
    CHECKPOINT_DB.parent.mkdir(parents=True, exist_ok=True)
    conn = await aiosqlite.connect(str(CHECKPOINT_DB))
    checkpointer = AsyncSqliteSaver(conn)
    return builder.compile(checkpointer=checkpointer)