"""Tool wrappers for the agent (Person 3).

LangChain tools that wrap the data-layer functions so they can be
called by the LLM via tool_use (ReAct pattern).

Per the contract (§6.2), the LLM has only 4 tools:
- search_manual, lookup_fault_table, query_incidents, asset_stats
check_parts, match_symptom and get_asset are called in CODE by nodes,
NOT exposed as LLM tools.
"""

from __future__ import annotations

from typing import Any

from langchain_core.tools import tool

from industrial_maintenance_assistant.data_tools.tools import lookup_fault_table, query_incidents, asset_stats


def _get_search_manual():
    """Import search_manual lazily to avoid hard dependency on pymupdf at module load."""
    from industrial_maintenance_assistant.knowledge.search import search_manual
    return search_manual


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
def search_manual_tool(query: str, k: int = 5) -> list[dict]:
    """Search the equipment manual for relevant passages."""
    search_manual = _get_search_manual()
    return search_manual(query, k=k)


# All available tools — only 4 exposed to the LLM per contract §6.2
ALL_TOOLS: list[Any] = [
    search_manual_tool,
    lookup_fault_table_tool,
    query_incidents_tool,
    asset_stats_tool,
]


def get_tools() -> list:
    """Return list of all tools for binding to LLM."""
    return ALL_TOOLS