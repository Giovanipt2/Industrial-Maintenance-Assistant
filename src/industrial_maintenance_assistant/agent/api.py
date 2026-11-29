"""Public API for the agent (Person 3).

Synchronous functions used by Streamlit and evaluation:
- start_run(message, thread_id) -> streams events
- resume_run(thread_id, decision) -> resumes after interrupt
- get_result(thread_id) -> final result dict
"""

from __future__ import annotations

from typing import Any, Iterator

from langchain_core.messages import HumanMessage, BaseMessage
from langgraph.types import Command

from industrial_maintenance_assistant.agent.graph import compile_graph
from industrial_maintenance_assistant.config import RECURSION_LIMIT

_compiled_graph = None
_checkpointer = None


def get_graph():
    global _compiled_graph, _checkpointer
    if _compiled_graph is None:
        _compiled_graph, _checkpointer = compile_graph()
    return _compiled_graph


def _serializable_update(update: dict) -> dict:
    """Filter out BaseMessage and other non-JSON-serialisable objects from an update."""
    clean = {}
    for key, value in update.items():
        if isinstance(value, BaseMessage):
            continue
        if isinstance(value, list):
            clean[key] = [
                item if not isinstance(item, BaseMessage)
                else {"type": item.type, "content": item.content}
                for item in value
            ]
        elif isinstance(value, dict):
            clean[key] = {
                k: v if not isinstance(v, BaseMessage)
                else {"type": v.type, "content": v.content}
                for k, v in value.items()
            }
        else:
            clean[key] = value
    return clean


def start_run(message: str, thread_id: str) -> Iterator[dict]:
    """Start a new agent run. Yields {node, update, done, interrupt_value}."""
    graph = get_graph()
    state = {
        "request": message,
        "thread_id": thread_id,
        "messages": [HumanMessage(content=message)],
    }
    config = {
        "configurable": {"thread_id": thread_id},
        "recursion_limit": RECURSION_LIMIT,
    }

    for event in graph.stream(state, config=config, stream_mode="updates"):
        for node_name, update in event.items():
            if node_name == "__interrupt__":
                yield {
                    "node": "human_approval",
                    "update": {},
                    "done": False,
                    "interrupt_value": update[0].value if update else {},
                }
                return
            yield {
                "node": node_name,
                "update": _serializable_update(update),
                "done": False,
            }

    yield {"node": "end", "update": {}, "done": True}


def resume_run(thread_id: str, decision: dict) -> Iterator[dict]:
    """Resume after interrupt. decision = {decision, comment, edits, approver}."""
    graph = get_graph()
    config = {
        "configurable": {"thread_id": thread_id},
        "recursion_limit": RECURSION_LIMIT,
    }

    for event in graph.stream(Command(resume=decision), config=config, stream_mode="updates"):
        for node_name, update in event.items():
            if node_name == "__interrupt__":
                yield {
                    "node": "human_approval",
                    "update": {},
                    "done": False,
                    "interrupt_value": update[0].value if update else {},
                }
                return
            yield {
                "node": node_name,
                "update": _serializable_update(update),
                "done": False,
            }

    yield {"node": "end", "update": {}, "done": True}


def get_result(thread_id: str) -> dict[str, Any]:
    """Get the final result for a thread.

    Uses state.next to return "waiting_approval" when paused for human input.
    """
    graph = get_graph()
    config = {"configurable": {"thread_id": thread_id}}

    state = graph.get_state(config)
    if not state.values:
        return {"status": "not_found"}

    v = state.values
    next_node = state.next

    # state.next is a tuple like ("human_approval",)
    if isinstance(next_node, (tuple, list)):
        next_node = next_node[0] if next_node else None

    if state.get("escalation_reason"):
        status = "escalated"
    elif next_node == "human_approval" and not v.get("final_answer"):
        status = "waiting_approval"
    else:
        status = "completed"

    return {
        "status": status,
        "hypotheses": v.get("hypotheses", []),
        "evidence": v.get("evidence", []),
        "plan": v.get("plan", []),
        "work_order_id": v.get("work_order_id"),
        "escalation_reason": v.get("escalation_reason"),
        "final_answer": v.get("final_answer"),
        "approval": v.get("approval"),
        "asset_id": v.get("asset_id"),
        "symptom": v.get("symptom"),
        "next_node": next_node,
    }