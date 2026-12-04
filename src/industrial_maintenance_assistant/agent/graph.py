"""LangGraph StateGraph of the agent: the 10 nodes, the routing functions and the checkpointer.

Fixed edges link nodes that always follow each other; conditional edges call a router
that reads the state (docs/PROJECT_DEFINITION.md §5.1).
"""

import functools
import sqlite3
import time
from collections.abc import Callable

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, StateGraph
from langgraph.graph.state import CompiledStateGraph

from industrial_maintenance_assistant import config
from industrial_maintenance_assistant.agent import nodes
from industrial_maintenance_assistant.agent.state import AgentState

Node = Callable[[AgentState], dict]


def route_intake(state: AgentState) -> str:
    """Hand off when intake found no machine, no manual symptom or an out-of-scope request."""
    return "handoff_to_expert" if state.get("escalation_reason") else "diagnose_agent"


def route_diagnose(state: AgentState) -> str:
    """Run the requested tools, answer a question, plan a repair, or hand off."""
    if state.get("escalation_reason"):
        return "handoff_to_expert"
    messages = state.get("messages", [])
    if messages and getattr(messages[-1], "tool_calls", None):
        return "diagnose_tools"
    return "respond" if state.get("intent") == "question" else "planner"


def route_executor(state: AgentState) -> str:
    """Prepare the next plan step, or validate once every step is prepared."""
    return "executor" if state.get("current_step", 0) < len(state.get("plan", [])) else "validate"


def route_validate(state: AgentState) -> str:
    """Ask the supervisor when the plan is valid; revise it otherwise.

    An edited plan with errors goes back to the supervisor, who wrote it, instead of
    being rewritten by the planner.
    """
    if state.get("escalation_reason"):
        return "handoff_to_expert"
    if state.get("validation_errors") and state.get("approval") != "edit":
        return "planner"
    return "human_approval"


def route_approval(state: AgentState) -> str:
    """Follow the supervisor's decision: approve, edit, reject, or cancel."""
    if state.get("escalation_reason"):
        return "handoff_to_expert"
    return {
        "approve": "create_work_order",
        "edit": "executor",
        "reject": "planner",
    }.get(state.get("approval", ""), "respond")


def _timed(node: Node) -> Node:
    """Wrap a node so that its run time is added to the state's elapsed_s."""

    @functools.wraps(node)
    def run(state: AgentState) -> dict:
        start = time.perf_counter()
        update = node(state)
        return {**update, "elapsed_s": round(time.perf_counter() - start, 3)}

    return run


def build_graph() -> StateGraph:
    """Declare the 10 nodes and their edges (not compiled)."""
    builder = StateGraph(AgentState)
    for name in (
        "intake",
        "diagnose_agent",
        "diagnose_tools",
        "planner",
        "executor",
        "validate",
        "human_approval",
        "create_work_order",
        "handoff_to_expert",
        "respond",
    ):
        builder.add_node(name, _timed(getattr(nodes, name)))
    builder.set_entry_point("intake")
    builder.add_conditional_edges("intake", route_intake, ["diagnose_agent", "handoff_to_expert"])
    builder.add_conditional_edges(
        "diagnose_agent",
        route_diagnose,
        ["diagnose_tools", "planner", "respond", "handoff_to_expert"],
    )
    builder.add_edge("diagnose_tools", "diagnose_agent")
    builder.add_edge("planner", "executor")
    builder.add_conditional_edges("executor", route_executor, ["executor", "validate"])
    builder.add_conditional_edges(
        "validate", route_validate, ["planner", "human_approval", "handoff_to_expert"]
    )
    builder.add_conditional_edges(
        "human_approval",
        route_approval,
        ["create_work_order", "executor", "planner", "respond", "handoff_to_expert"],
    )
    builder.add_edge("create_work_order", "respond")
    builder.add_edge("handoff_to_expert", "respond")
    builder.add_edge("respond", END)
    return builder


def compile_graph() -> tuple[CompiledStateGraph, SqliteSaver]:
    """Compile the graph with a SQLite checkpointer in config.CHECKPOINT_DB.

    Returns:
        The compiled graph and its checkpointer.
    """
    config.CHECKPOINT_DB.parent.mkdir(parents=True, exist_ok=True)
    # The UI and the evaluation may resume a thread from another thread of the process.
    connection = sqlite3.connect(str(config.CHECKPOINT_DB), check_same_thread=False)
    checkpointer = SqliteSaver(connection)
    return build_graph().compile(checkpointer=checkpointer), checkpointer
