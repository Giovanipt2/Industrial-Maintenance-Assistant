"""LangGraph StateGraph for the agent (Person 3).

Wires all 10 nodes with conditional edges, sync SQLite checkpointer.
No `_next` field in state; routers read real fields.
"""

from __future__ import annotations

import sqlite3
from langgraph.graph import StateGraph, END
from langgraph.checkpoint.sqlite import SqliteSaver

from industrial_maintenance_assistant.config import CHECKPOINT_DB, RECURSION_LIMIT
from industrial_maintenance_assistant.agent.state import AgentState
from industrial_maintenance_assistant.agent import nodes


def build_graph() -> StateGraph:
    builder = StateGraph(AgentState)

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

    builder.set_entry_point("intake")

    # Conditional edges (router reads state)
    builder.add_conditional_edges("intake", nodes.route_intake, {
        "diagnose_agent": "diagnose_agent",
        "handoff_to_expert": "handoff_to_expert",
    })
    builder.add_conditional_edges("diagnose_agent", nodes.route_diagnose, {
        "diagnose_tools": "diagnose_tools",
        "planner": "planner",
        "handoff_to_expert": "handoff_to_expert",
    })
    # diagnose_tools → diagnose_agent is a direct edge (loop back for ReAct)
    builder.add_edge("diagnose_tools", "diagnose_agent")
    builder.add_conditional_edges("planner", nodes.route_planner, {"executor": "executor"})
    builder.add_conditional_edges("executor", nodes.route_executor, {
        "executor": "executor",
        "validate": "validate",
    })
    builder.add_conditional_edges("validate", nodes.route_validate, {
        "planner": "planner",
        "human_approval": "human_approval",
        "handoff_to_expert": "handoff_to_expert",
    })
    builder.add_conditional_edges("human_approval", nodes.route_approval, {
        "create_work_order": "create_work_order",
        "validate": "validate",
        "planner": "planner",
        "respond": "respond",
    })
    builder.add_conditional_edges("create_work_order", nodes.route_work_order, {"respond": "respond"})
    builder.add_conditional_edges("handoff_to_expert", nodes.route_handoff, {"respond": "respond"})
    # respond → END directly
    builder.add_edge("respond", END)

    return builder


def compile_graph():
    builder = build_graph()
    CHECKPOINT_DB.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(CHECKPOINT_DB), check_same_thread=False)
    checkpointer = SqliteSaver(conn)
    compiled = builder.compile(checkpointer=checkpointer)
    return compiled, checkpointer