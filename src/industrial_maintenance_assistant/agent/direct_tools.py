"""Direct tool wrappers for the agent (Person 3).

Wraps the Person 2 data tools as LangChain tools so they can be bound
to the LLM for ReAct tool calling. No MCP — direct imports only.
"""

from __future__ import annotations

from typing import Any
from langchain_core.tools import tool

from src.data_tools.tools import (
    match_symptom, get_asset, check_parts,
    lookup_fault_table, query_incidents, asset_stats,
)


@tool
def match_symptom_tool(text: str) -> tuple[int | None, float]:
    """Map free-text symptom to a symptom_id (1-19) with similarity score."""
    return match_symptom(text)


@tool
def get_asset_tool(asset_id: str) -> dict | None:
    """Look up a machine by asset id."""
    return get_asset(asset_id)


@tool
def check_parts_tool(parts: list[str]) -> list[dict]:
    """Check stock status and lead time for parts."""
    return check_parts(parts)


@tool
def lookup_fault_table_tool(symptom_id: int | None = None,
                            symptom: str | None = None) -> list[dict]:
    """Look up troubleshooting steps from the fault table."""
    return lookup_fault_table(symptom_id=symptom_id, symptom=symptom)


@tool
def query_incidents_tool(asset_id: str, symptom_id: int | None = None,
                         since: str | None = None, limit: int = 20) -> list[dict]:
    """Query incident history for an asset."""
    return query_incidents(asset_id=asset_id, symptom_id=symptom_id,
                           since=since, limit=limit)


@tool
def asset_stats_tool(asset_id: str, window_days: int = 365) -> dict:
    """Return MTBF, MTTR, failure stats for an asset."""
    return asset_stats(asset_id=asset_id, window_days=window_days)


# All direct tools available to the agent
DIRECT_TOOLS: list[Any] = [
    match_symptom_tool,
    get_asset_tool,
    check_parts_tool,
    lookup_fault_table_tool,
    query_incidents_tool,
    asset_stats_tool,
]


def get_available_tools() -> list[Any]:
    """Return the list of all tools available to the agent."""
    return DIRECT_TOOLS


def get_tool_by_name(name: str) -> Any | None:
    """Look up a tool by its name."""
    for t in DIRECT_TOOLS:
        if t.name == name:
            return t
    return None