"""Tests of the catalogue tools: get_asset, lookup_fault_table, check_parts, match_symptom."""

import pytest

from industrial_maintenance_assistant.data_tools.tools import (
    check_parts,
    get_asset,
    lookup_fault_table,
    match_symptom,
)


@pytest.mark.parametrize(
    "raw",
    [
        "GEN-03",
        "gen3",
        "GEN 3",
        "gen-03",
        " Gen_03 ",
        "generator 3",
        "genset #3",
        "gen three",
        "third generator",
        "the 3rd gen",
    ],
)
def test_get_asset_normalises_ids(raw: str) -> None:
    asset = get_asset(raw)
    assert asset is not None and asset["asset_id"] == "GEN-03"


@pytest.mark.parametrize(
    "raw", ["GEN-07", "GEN-00", "generator 9", "seventh generator", "the generator", "pump 3", ""]
)
def test_get_asset_unknown_returns_none(raw: str) -> None:
    assert get_asset(raw) is None


def test_lookup_fault_table_symptom_11() -> None:
    steps = lookup_fault_table(11)
    assert [step["step"] for step in steps] == [1, 2, 3, 4, 5]
    assert [step["cause"] for step in steps] == [
        "Generator set overload",
        "Low coolant level",
        "Low oil level",
        "Air intake obstruction",
        "Loose fan belt",
    ]
    assert {step["page"] for step in steps} == {77}
    assert steps[1]["parts"] == ["Antifreeze (MIL-A-46153)"]
    assert steps[0]["parts"] == []
    # 11.1 was set to operator by hand (the operator reduces the load); 11.5 is escalated.
    assert [step["level"] for step in steps] == ["operator"] * 4 + ["next_higher"]


def test_fault_parts_feed_check_parts() -> None:
    # The planner passes a step's parts to check_parts: names must match the inventory.
    coolant_step = lookup_fault_table(11)[1]
    [antifreeze] = check_parts(coolant_step["parts"])
    assert antifreeze["item"] == "Antifreeze (MIL-A-46153)" and antifreeze["in_stock"] is False


@pytest.mark.parametrize("symptom_id", [0, 20])
def test_lookup_fault_table_rejects_unknown_id(symptom_id: int) -> None:
    with pytest.raises(ValueError, match="1 to 19"):
        lookup_fault_table(symptom_id)


def test_lookup_fault_table_needs_an_argument() -> None:
    with pytest.raises(ValueError):
        lookup_fault_table()


def test_lookup_fault_table_prefers_symptom_id() -> None:
    # The id wins, so the out-of-manual text is never embedded.
    steps = lookup_fault_table(11, symptom="the paint is peeling")
    assert {step["symptom_id"] for step in steps} == {11}


def test_check_parts_known_unknown_and_out_of_stock() -> None:
    fan_belt, unknown, antifreeze = check_parts(["fan belt", "flux capacitor", "ANTIFREEZE"])
    assert fan_belt["item"] == "Fan belt" and fan_belt["in_stock"] is True
    assert fan_belt["quantity"] > 0
    assert unknown == {
        "item": "flux capacitor",
        "in_stock": False,
        "quantity": None,
        "lead_time_days": None,
    }
    assert antifreeze["item"] == "Antifreeze (MIL-A-46153)"
    assert antifreeze["in_stock"] is False and antifreeze["quantity"] == 0


def test_check_parts_accepts_a_misspelt_name() -> None:
    [part] = check_parts(["air cleaner elemnt"])
    assert part["item"] == "Air cleaner element"


@pytest.mark.ollama
@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("engine running hot, coolant temperature light on", 11),
        ("thick black smoke coming out of the exhaust", 9),
        ("the paint on the enclosure is peeling", None),
    ],
)
def test_match_symptom_best_candidate(text: str, expected: int | None) -> None:
    candidates = match_symptom(text)
    assert (candidates[0]["symptom_id"] if candidates else None) == expected


@pytest.mark.ollama
def test_match_symptom_top_3_holds_the_right_malfunction() -> None:
    # "Fails to crank" (1) is often ranked below "cranks but fails to start" (2): the
    # intake LLM chooses among the candidates, so the right one must be among them.
    candidates = match_symptom("Starter won't crank the engine at all, totally dead", k=3)
    assert 1 in [candidate["symptom_id"] for candidate in candidates]


def test_match_symptom_rejects_bad_k() -> None:
    with pytest.raises(ValueError):
        match_symptom("engine overheating", k=0)


@pytest.mark.ollama
def test_lookup_fault_table_by_text() -> None:
    steps = lookup_fault_table(symptom="engine overheating, temperature light on")
    assert {step["symptom_id"] for step in steps} == {11}
