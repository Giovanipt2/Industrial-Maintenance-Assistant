"""Tool wrappers for the agent (Person 3).

LangChain tools that wrap the data-layer functions so they can be
called by the LLM via tool_use (ReAct pattern).
"""

from __future__ import annotations

from typing import Any

from langchain_core.tools import tool

from data_tools.tools import (
    match_symptom, get_asset, lookup_fault_table,
    query_incidents, asset_stats, check_parts
)


def _get_search_manual():
    """Import search_manual lazily to avoid hard dependency on pymupdf at module load."""
    from knowledge.search import search_manual
    return search_manual


@tool
def match_symptom_tool(text: str, k: int = 3) -> list[dict]:
    """Map free-text symptom to malfunction candidates from the manual."""
    return match_symptom(text, k=k)


@tool
def get_asset_tool(asset_id: str) -> dict | None:
    """Look up a machine by asset id (GEN-01 to GEN-06)."""
    return get_asset(asset_id)


@tool
def lookup_fault_table_tool(symptom_id: int | None = None,
                            symptom: str | None = None) -> list[dict]:
    """Get troubleshooting steps for a malfunction."""
    return lookup_fault_table(symptom_id=symptom_id, symptom=symptom)


@tool
def query_incidents_tool(asset_id: str, symptom_id: int | None = None,
                         since: str | None = None, limit: int = 20) -> list[dict]:
    """Query incident history for a machine."""
    return query_incidents(asset_id=asset_id, symptom_id=symptom_id,
                           since=since, limit=limit)


@tool
def asset_stats_tool(asset_id: str, window_days: int = 365) -> dict:
    """Get MTBF, MTTR, failure counts for a machine."""
    return asset_stats(asset_id=asset_id, window_days=window_days)


@tool
def check_parts_tool(parts: list[str]) -> list[dict]:
    """Check stock availability and lead time for parts."""
    return check_parts(parts)


@tool
def search_manual_tool(query: str, k: int = 5) -> list[dict]:
    """Search the equipment manual for relevant passages."""
    search_manual = _get_search_manual()
    return search_manual(query, k=k)


# All available tools
ALL_TOOLS: list[Any] = [
    match_symptom_tool,
    get_asset_tool,
    lookup_fault_table_tool,
    query_incidents_tool,
    asset_stats_tool,
    check_parts_tool,
    search_manual_tool,
]


def get_tools() -> list:
    """Return list of all tools for binding to LLM."""
    return ALL_TOOLS