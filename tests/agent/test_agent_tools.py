"""Tests of the agent's LLM tools: names, descriptions and result compaction."""

import json

from industrial_maintenance_assistant.agent.tools import DIAGNOSE_TOOLS, compact_result


def test_tools_keep_the_contract_names_and_docstrings() -> None:
    names = [tool.name for tool in DIAGNOSE_TOOLS]
    assert names == ["search_manual", "lookup_fault_table", "query_incidents", "asset_stats"]
    for tool in DIAGNOSE_TOOLS:
        assert "Returns:" in tool.description, tool.name


def test_compact_result_keeps_small_results_whole() -> None:
    assert json.loads(compact_result({"a": 1})) == {"a": 1}
    assert json.loads(compact_result([1, 2, 3])) == [1, 2, 3]


def test_compact_result_trims_long_lists_and_stays_valid_json() -> None:
    items = [{"incident_id": f"INC-{n:04d}", "text": "x" * 200} for n in range(50)]
    text = compact_result(items, max_chars=2000)
    data = json.loads(text)
    assert len(text) <= 2000
    assert data[0] == items[0]
    assert data[-1]["note"].startswith(f"{50 - (len(data) - 1)} more items not shown")
