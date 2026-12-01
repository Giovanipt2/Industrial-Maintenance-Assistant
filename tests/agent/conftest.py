"""Fixtures of the agent tests: a scripted LLM, fixed symptom candidates, temporary runtime files.

The nodes run over the committed data (CSV, SQLite, chunks.jsonl); only the chat model
and the embeddings of match_symptom are replaced, so these tests need no Ollama.
"""

from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from langchain_core.messages import BaseMessage

from industrial_maintenance_assistant import config
from industrial_maintenance_assistant.agent import api, nodes
from industrial_maintenance_assistant.data_tools.tools import lookup_fault_table

OVERHEATING = "COOLANT TEMPERATURE indicator indicates engine overheating."
CANDIDATES = [
    {"symptom_id": 11, "symptom": OVERHEATING, "similarity": 0.71},
    {"symptom_id": 4, "symptom": "Engine stops suddenly.", "similarity": 0.58},
]


class FakeLLM:
    """Scripted chat model: each invoke returns the next queued reply, or raises it.

    bind_tools and with_structured_output return the same object, so the three ways
    the nodes call the model share one queue, in the order of the calls.
    """

    def __init__(self, replies: list[object]) -> None:
        self.replies = list(replies)
        self.prompts: list[list[BaseMessage]] = []

    def bind_tools(self, tools: list) -> "FakeLLM":
        """Return the same model (the tools are not needed by the script)."""
        return self

    def with_structured_output(self, schema: type) -> "FakeLLM":
        """Return the same model (the script queues schema instances)."""
        return self

    def invoke(self, messages: list[BaseMessage]) -> object:
        """Record the prompt and return the next reply; raise it if it is an exception."""
        self.prompts.append(messages)
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply


@pytest.fixture
def script_llm(monkeypatch: pytest.MonkeyPatch) -> Callable[..., FakeLLM]:
    """Return a function that installs a FakeLLM with the given replies in place of get_llm."""

    def install(*replies: object) -> FakeLLM:
        llm = FakeLLM(list(replies))
        monkeypatch.setattr(nodes, "get_llm", lambda: llm)
        return llm

    return install


@pytest.fixture
def candidates(monkeypatch: pytest.MonkeyPatch) -> list[dict]:
    """Replace match_symptom (it needs Ollama embeddings) by two fixed candidates."""
    monkeypatch.setattr(nodes, "match_symptom", lambda text: CANDIDATES)
    return CANDIDATES


@pytest.fixture
def runtime(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """Send checkpoints, work-order files and table to a temporary directory.

    The compiled graph is cached with its checkpointer, so the cache is cleared before
    and after the test.
    """
    monkeypatch.setattr(config, "CHECKPOINT_DB", tmp_path / "checkpoints.db")
    monkeypatch.setattr(config, "WORK_ORDERS_DIR", tmp_path / "work_orders")
    monkeypatch.setattr(config, "WORK_ORDERS_DB", tmp_path / "runtime" / "work_orders.db")
    api.get_graph.cache_clear()
    yield tmp_path
    api.get_graph.cache_clear()


@pytest.fixture
def approved_state() -> dict:
    """GEN-03 overheating, approved: coolant check (awaiting antifreeze), then the fan belt."""
    steps = {step["step"]: step for step in lookup_fault_table(11)}
    plan = [nodes._plan_step(rank, steps[n], "") for rank, n in enumerate((2, 5), start=1)]
    state = {
        "request": "GEN-03 is overheating again",
        "intent": "diagnosis",
        "asset_id": "GEN-03",
        "symptom_id": 11,
        "symptom": OVERHEATING,
        "hypotheses": [
            {"step": 5, "cause": "Loose fan belt", "confidence": 0.8, "evidence": ["open WO-0115"]}
        ],
        "plan": plan,
        "current_step": 0,
    }
    while state["current_step"] < len(plan):
        state |= nodes.executor(state)
    return state | {"approval": "approve", "approver": "M. Dupont", "work_order_id": "WO-0130"}
