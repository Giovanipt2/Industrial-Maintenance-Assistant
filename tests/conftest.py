"""Shared pytest configuration: skip tests whose Ollama server or search index is missing."""

import urllib.request

import pytest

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
