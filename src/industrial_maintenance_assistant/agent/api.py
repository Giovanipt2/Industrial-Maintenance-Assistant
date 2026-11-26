"""Public API for the agent (Person 3).

async functions used by Streamlit (P4) and evaluation (P4):
- start_run(message, thread_id) -> streams events, stops at interrupt or end
- resume_run(thread_id, decision) -> resumes after interrupt
- get_result(thread_id) -> final result dict
"""

from __future__ import annotations

import asyncio
from typing import Any, Iterator
from langchain_core.messages import HumanMessage

from industrial_maintenance_assistant.agent.graph import compile_graph
from industrial_maintenance_assistant.agent.state import AgentState


_compiled_graph = None


async def _get_graph():
    global _compiled_graph
    if _compiled_graph is None:
        _compiled_graph = await compile_graph()
    return _compiled_graph


async def start_run(message: str, thread_id: str) -> Iterator[dict]:
    """Start a new agent run. Streams {node, update} events.

    Stops at interrupt (human_approval) or at end.
    Yields dicts with keys: node, update, done, interrupt_value
    """
    graph = await _get_graph()
    state: AgentState = {
        "request": message,
        "thread_id": thread_id,
        "messages": [HumanMessage(content=message)],
    }

    config = {"configurable": {"thread_id": thread_id}}

    async for event in graph.astream(state, config=config, stream_mode="updates"):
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
                "update": update,
                "done": False,
            }

    yield {"node": "end", "update": {}, "done": True}


async def resume_run(thread_id: str, decision: dict) -> Iterator[dict]:
    """Resume after a human_approval interrupt.

    decision = {decision: approve|edit|reject|cancel, comment, edits, approver}
    """
    graph = await _get_graph()
    config = {"configurable": {"thread_id": thread_id}}

    async for event in graph.astream(
        Command(resume=decision), config=config, stream_mode="updates"
    ):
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
                "update": update,
                "done": False,
            }

    yield {"node": "end", "update": {}, "done": True}


async def get_result(thread_id: str) -> dict:
    """Get the final result for a thread."""
    graph = await _get_graph()
    config = {"configurable": {"thread_id": thread_id}}

    state = await graph.aget_state(config)
    if state is None:
        return {"status": "not_found"}

    values = state.values
    return {
        "status": "completed",
        "hypotheses": values.get("hypotheses", []),
        "evidence": values.get("evidence", []),
        "plan": values.get("plan", []),
        "work_order_id": values.get("work_order_id"),
        "escalation_reason": values.get("escalation_reason"),
        "final_answer": values.get("final_answer"),
        "approval": values.get("approval"),
        "asset_id": values.get("asset_id"),
        "symptom": values.get("symptom"),
        "diagnosis_status": values.get("diagnosis_status"),
    }