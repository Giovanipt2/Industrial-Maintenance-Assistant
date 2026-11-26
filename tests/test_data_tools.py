"""Unit tests for src/data_tools/tools.py (Person 2)."""

from __future__ import annotations

from src.data_tools.tools import (
    asset_stats,
    check_parts,
    get_asset,
    lookup_fault_table,
    match_symptom,
    query_incidents,
)


class TestMatchSymptom:
    def test_exact_match(self):
        sid, score = match_symptom("Engine overheating")
        assert sid is not None
        assert score >= 0.5

    def test_partial_match(self):
        sid, score = match_symptom("engine is overheating again")
        assert sid is not None
        assert score >= 0.5

    def test_no_match(self):
        sid, score = match_symptom("unrelated quantum physics question")
        assert sid is None
        assert score == 0.0


class TestGetAsset:
    def test_existing_asset(self):
        asset = get_asset("GEN-03")
        assert asset is not None
        assert asset["asset_id"] == "GEN-03"
        assert asset["model"] == "MEP-803A"

    def test_unknown_asset(self):
        assert get_asset("GEN-99") is None


class TestLookupFaultTable:
    def test_by_symptom_id(self):
        rows = lookup_fault_table(symptom_id=5)
        assert len(rows) > 0
        assert all(r["symptom_id"] == 5 for r in rows)
        assert rows[0]["symptom"] == "Engine overheating"

    def test_by_symptom_text(self):
        rows = lookup_fault_table(symptom="engine overheating")
        assert len(rows) > 0
        assert all(r["symptom_id"] == 5 for r in rows)

    def test_unknown_symptom(self):
        rows = lookup_fault_table(symptom_id=999)
        assert rows == []

    def test_row_structure(self):
        rows = lookup_fault_table(symptom_id=1)
        assert len(rows) > 0
        row = rows[0]
        assert set(row.keys()) == {
            "symptom_id", "symptom", "step",
            "test_or_inspection", "corrective_action", "wp", "page",
        }


class TestQueryIncidents:
    def test_returns_list(self):
        rows = query_incidents("GEN-03", limit=5)
        assert isinstance(rows, list)
        for row in rows:
            assert row["asset_id"] == "GEN-03"

    def test_filter_by_symptom(self):
        rows = query_incidents("GEN-03", symptom_id=5, limit=10)
        for row in rows:
            assert row["symptom_id"] == 5

    def test_limit(self):
        rows = query_incidents("GEN-05", limit=3)
        assert len(rows) <= 3


class TestAssetStats:
    def test_returns_dict(self):
        stats = asset_stats("GEN-03")
        assert isinstance(stats, dict)
        assert "failures_last_window" in stats
        assert "failures_by_symptom" in stats
        assert "mtbf_days" in stats
        assert "mttr_hours" in stats
        assert "last_intervention" in stats
        assert "repeat_failure" in stats

    def test_unknown_asset(self):
        stats = asset_stats("GEN-99")
        assert stats["failures_last_window"] == 0
        assert stats["failures_by_symptom"] == {}
        assert stats["mtbf_days"] == 0.0
        assert stats["mttr_hours"] == 0.0
        assert stats["last_intervention"] is None
        assert stats["repeat_failure"] is False


class TestCheckParts:
    def test_known_part_in_stock(self):
        results = check_parts(["oil filter"])
        assert len(results) == 1
        assert results[0]["item"] == "Oil filter"
        assert results[0]["in_stock"] is True
        assert results[0]["quantity"] > 0

    def test_known_part_out_of_stock(self):
        results = check_parts(["fuel injector"])
        assert len(results) == 1
        assert results[0]["item"] == "Fuel injector"
        assert results[0]["in_stock"] is False
        assert results[0]["quantity"] == 0

    def test_unknown_part(self):
        results = check_parts(["nonexistent widget"])
        assert len(results) == 1
        assert results[0]["in_stock"] is False
        assert results[0]["lead_time_days"] == -1

    def test_multiple_parts(self):
        results = check_parts(["oil filter", "fuel injector", "air filter"])
        assert len(results) == 3