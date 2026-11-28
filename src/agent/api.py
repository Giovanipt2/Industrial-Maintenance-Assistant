"""Public API for the agent (Person 3).

async functions used by Streamlit and evaluation:
- start_run(message, thread_id) -> streams events
- resume_run(thread_id, decision) -> resumes after interrupt
- get_result(thread_id) -> final result dict
"""

from __future__ import annotations

import asyncio
from typing import Any, Iterator

from langchain_core.messages import HumanMessage
from industrial_maintenance_assistant.agent.graph import compile_graph

_compiled_graph = None


async def get_graph():
    global _compiled_graph
    if _compiled_graph is None:
        _compiled_graph = await compile_graph()
    return _compiled_graph


async def start_run(message: str, thread_id: str) -> Iterator[dict]:
    """Start a new agent run. Yields {node, update, done, interrupt_value}."""
    graph = await get_graph()
    state = {
        "request": message,
        "thread_id": thread_id,
        "messages": [HumanMessage(content=message)],
    }
    config = {"configurable": {"thread_id": thread_id}}

    async for event in graph.astream(state, config=config, stream_mode="updates"):
        for node_name, update in event.items():
            if node_name == "__interrupt__":
                yield {"node": "human_approval", "update": {}, "done": False,
                       "interrupt_value": update[0].value if update else {}}
                return
            yield {"node": node_name, "update": update, "done": False}

    yield {"node": "end", "update": {}, "done": True}


async def resume_run(thread_id: str, decision: dict) -> Iterator[dict]:
    """Resume after interrupt. decision = {decision, comment, edits, approver}."""
    from langgraph.types import Command
    graph = await get_graph()
    config = {"configurable": {"thread_id": thread_id}}

    async for event in graph.astream(Command(resume=decision), config=config, stream_mode="updates"):
        for node_name, update in event.items():
            if node_name == "__interrupt__":
                yield {"node": "human_approval", "update": {}, "done": False,
                       "interrupt_value": update[0].value if update else {}}
                return
            yield {"node": node_name, "update": update, "done": False}

    yield {"node": "end", "update": {}, "done": True}


async def get_result(thread_id: str) -> dict[str, Any]:
    """Get the final result for a thread."""
    graph = await get_graph()
    config = {"configurable": {"thread_id": thread_id}}

    state = await graph.aget_state(config)
    if state is None:
        return {"status": "not_found"}

    v = state.values
    return {
        "status": "completed",
        "hypotheses": v.get("hypotheses", []),
        "evidence": v.get("evidence", []),
        "plan": v.get("plan", []),
        "work_order_id": v.get("work_order_id"),
        "escalation_reason": v.get("escalation_reason"),
        "final_answer": v.get("final_answer"),
        "approval": v.get("approval"),
        "asset_id": v.get("asset_id"),
        "symptom": v.get("symptom"),
    }