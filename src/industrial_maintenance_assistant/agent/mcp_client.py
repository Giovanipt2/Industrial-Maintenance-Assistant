"""MCP client setup for the agent (Person 3).

Connects to MCP servers served by Roles 1+2 (knowledge + maintenance-data).
If MCP servers are not available, falls back to direct imports of
match_symptom, get_asset, check_parts from src.data_tools.tools.
"""

from __future__ import annotations

import os
from typing import Any
from langchain_mcp_adapters.client import MultiServerMCPClient

from industrial_maintenance_assistant.config import settings


class MCPClientManager:
    """Manages MCP client sessions and provides tools to the agent."""

    def __init__(self) -> None:
        self._client: MultiServerMCPClient | None = None
        self._tools: list[Any] = []

    async def connect(self) -> list[Any]:
        """Connect to MCP servers and return the list of tools."""
        try:
            self._client = MultiServerMCPClient(settings.mcp_servers)
            self._tools = await self._client.get_tools()
            return self._tools
        except Exception:
            # MCP servers not available yet — fall back to direct imports
            self._tools = []
            return self._tools

    @property
    def tools(self) -> list[Any]:
        return self._tools

    async def aclose(self) -> None:
        if self._client is not None:
            try:
                await self._client.aclose()
            except Exception:
                pass


# Direct-import tools (always available, from Role 1+2)
def _get_direct_tools() -> list[Any]:
    """Return tools imported directly from src.data_tools.tools."""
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

    return [match_symptom_tool, get_asset_tool, check_parts_tool,
            lookup_fault_table_tool, query_incidents_tool, asset_stats_tool]


mcp_manager = MCPClientManager()