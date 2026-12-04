"""Public API of the agent: the only module the Streamlit app and the evaluation import.

start_run and resume_run stream the graph node by node and stop at the supervisor's
approval (interrupt) or at the end; get_result reads the final state of a thread
(docs/PROJECT_DEFINITION.md §6.1).
"""

from collections.abc import Iterator
from functools import lru_cache
from typing import Any

from langchain_core.messages import BaseMessage, HumanMessage
from langgraph.graph.state import CompiledStateGraph
from langgraph.types import Command

from industrial_maintenance_assistant import config
from industrial_maintenance_assistant.agent.graph import compile_graph

APPROVAL_NODE = "human_approval"
RUN_NAME = "maintenance-assistant"


@lru_cache(maxsize=1)
def get_graph() -> CompiledStateGraph:
    """Compile the agent graph once per process (lru_cache), with its checkpointer."""
    graph, _ = compile_graph()
    return graph


def start_run(message: str, thread_id: str) -> Iterator[dict]:
    """Start a run for a technician's message and stream its events.

    Args:
        message: The technician's request, e.g. "GEN-03 is overheating again".
        thread_id: Id of the conversation; reuse it in resume_run and get_result.

    Yields:
        {node, update, done} after each node; at the supervisor's approval
        {node: "human_approval", interrupt_value, done: False}; at the end
        {node: "end", done: True}.
    """
    state = {"request": message, "thread_id": thread_id, "messages": [HumanMessage(message)]}
    yield from _stream(state, thread_id)


def resume_run(thread_id: str, decision: dict) -> Iterator[dict]:
    """Resume a run paused at the approval with the supervisor's decision.

    Args:
        thread_id: Id of the paused run.
        decision: {decision: approve | edit | reject | cancel, comment, edits, approver}.

    Yields:
        The same events as start_run.
    """
    yield from _stream(Command(resume=decision), thread_id)


def get_result(thread_id: str) -> dict[str, Any]:
    """Read the result of a run.

    Args:
        thread_id: Id of the run.

    Returns:
        {status, hypotheses, evidence, plan, work_order_id, escalation_reason,
        final_answer} plus priority, tool_calls (name and arguments, in order),
        llm_calls, elapsed_s (agent time, without the supervisor's wait), asset_id,
        symptom, approval and next_node. status is "not_found", "waiting_approval",
        "escalated", "cancelled", "answered", "completed" or "running".
    """
    snapshot = get_graph().get_state(_run_config(thread_id))
    values = snapshot.values
    if not values:
        return {"status": "not_found"}
    next_node = snapshot.next[0] if snapshot.next else None
    return {
        "status": run_status(values, next_node),
        "hypotheses": values.get("hypotheses", []),
        "evidence": values.get("evidence", []),
        "plan": values.get("plan", []),
        "work_order_id": values.get("work_order_id"),
        "escalation_reason": values.get("escalation_reason"),
        "final_answer": values.get("final_answer"),
        "priority": values.get("priority"),
        "tool_calls": values.get("tool_log", []),
        "llm_calls": values.get("llm_calls", 0),
        "elapsed_s": round(values.get("elapsed_s", 0.0), 2),
        "asset_id": values.get("asset_id"),
        "symptom": values.get("symptom"),
        "approval": values.get("approval"),
        "next_node": next_node,
    }


def run_status(values: dict, next_node: str | None) -> str:
    """Summarise a run's state as one status word (see get_result)."""
    if next_node == APPROVAL_NODE:
        return "waiting_approval"
    if next_node is not None or not values.get("final_answer"):
        return "running"
    if values.get("escalation_reason"):
        return "escalated"
    if values.get("work_order_id"):
        return "completed"
    if values.get("intent") == "question":
        return "answered"
    return "cancelled"


def _run_config(thread_id: str) -> dict:
    """LangGraph run config: thread, recursion limit and LangSmith metadata."""
    return {
        "configurable": {"thread_id": thread_id},
        "recursion_limit": config.RECURSION_LIMIT,
        "run_name": RUN_NAME,
        "metadata": {
            **config.LANGSMITH_METADATA,
            "thread_id": thread_id,
            "model": config.LLM_MODEL,
        },
    }


def _stream(graph_input: dict | Command, thread_id: str) -> Iterator[dict]:
    """Stream the graph's node updates until the approval interrupt or the end."""
    for event in get_graph().stream(graph_input, _run_config(thread_id), stream_mode="updates"):
        for node, update in event.items():
            if node == "__interrupt__":
                yield {
                    "node": APPROVAL_NODE,
                    "update": {},
                    "done": False,
                    "interrupt_value": update[0].value if update else {},
                }
                return
            yield {"node": node, "update": _serializable(update or {}), "done": False}
    yield {"node": "end", "update": {}, "done": True}


def _serializable(update: dict) -> dict:
    """Replace LangChain messages by {type, content, tool_calls} so the update is JSON-safe."""

    def plain(value: object) -> object:
        if isinstance(value, BaseMessage):
            return {
                "type": value.type,
                "content": value.content,
                "tool_calls": getattr(value, "tool_calls", []),
            }
        if isinstance(value, list):
            return [plain(item) for item in value]
        if isinstance(value, dict):
            return {key: plain(item) for key, item in value.items()}
        return value

    return {key: plain(value) for key, value in update.items()}
