"""LLM tools of diagnose_agent: four data-layer contract functions, and result compaction.

The functions' own docstrings are the tool descriptions the LLM reads (when to use the
tool, arguments, returned keys). check_parts, match_symptom, get_asset and
manual_warnings are called in code by the nodes, never by the LLM (docs/PROJECT_DEFINITION.md §6.2).
"""

import json

from langchain_core.tools import BaseTool, tool

from industrial_maintenance_assistant import config
from industrial_maintenance_assistant.data_tools.tools import (
    asset_stats,
    lookup_fault_table,
    query_incidents,
)
from industrial_maintenance_assistant.knowledge.search import search_manual

DIAGNOSE_TOOLS: list[BaseTool] = [
    tool(function) for function in (search_manual, lookup_fault_table, query_incidents, asset_stats)
]
TOOLS_BY_NAME: dict[str, BaseTool] = {t.name: t for t in DIAGNOSE_TOOLS}


def compact_result(result: object, max_chars: int = config.TOOL_RESULT_MAX_CHARS) -> str:
    """Serialise a tool result as JSON text for the LLM, at most about max_chars long.

    A list that is too long keeps its first items (tools return the most relevant or
    most recent first) and ends with a note saying how many items were left out, so the
    JSON stays valid instead of being cut in the middle.

    Args:
        result: The tool's return value (JSON-safe by contract).
        max_chars: Length budget of the text.

    Returns:
        JSON text.
    """
    text = json.dumps(result, ensure_ascii=False)
    if len(text) <= max_chars or not isinstance(result, list):
        return text
    kept = list(result)
    while kept:
        kept.pop()
        note = {"note": f"{len(result) - len(kept)} more items not shown; narrow the query."}
        text = json.dumps([*kept, note], ensure_ascii=False)
        if len(text) <= max_chars:
            return text
    return text
