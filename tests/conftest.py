"""Shared pytest configuration and fixtures.

Skips the tests whose Ollama server or search index is missing, and provides a scripted
LLM, fixed symptom candidates and temporary runtime files to the agent and app tests:
the nodes run over the committed data, only the chat model and the embeddings of
match_symptom are replaced.
"""

import urllib.request
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from langchain_core.messages import BaseMessage

from industrial_maintenance_assistant import config
from industrial_maintenance_assistant.agent import api, nodes
from industrial_maintenance_assistant.config import INDEX_DIR, OLLAMA_BASE_URL

OLLAMA_TIMEOUT_S = 2


def _ollama_reachable() -> bool:
    """Return True if the Ollama server at OLLAMA_BASE_URL answers within the timeout."""
    try:
        with urllib.request.urlopen(f"{OLLAMA_BASE_URL}/api/version", timeout=OLLAMA_TIMEOUT_S):
            return True
    except OSError:
        # URLError, connection refused and timeouts are all subclasses of OSError.
        return False


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    """Mark the collected ``ollama`` tests as skipped when the server is not reachable.

    Args:
        config: The pytest configuration (unused, required by the hook signature).
        items: The collected test items, modified in place.
    """
    ollama_items = [item for item in items if "ollama" in item.keywords]
    if not ollama_items or _ollama_reachable():
        return
    skip = pytest.mark.skip(reason=f"Ollama is not reachable at {OLLAMA_BASE_URL}")
    for item in ollama_items:
        item.add_marker(skip)


@pytest.fixture
def search_index() -> None:
    """Skip the test when the search index has not been built (it is git-ignored)."""
    if not INDEX_DIR.is_dir():
        pytest.skip("Search index not built. Run: uv run python scripts/build_index.py")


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
