"""Tests of the app's run view: the timeline sentences, the plan table and the graph."""

from pathlib import Path

from run_view import (
    PAUSED,
    demote_headings,
    describe_event,
    graph_dot,
    plan_order,
    plan_rows,
    waiting_hint,
)

from industrial_maintenance_assistant.agent import api

REQUEST = "GEN-03 is overheating again, temperature light after 2 h under load"
SYMPTOM_ID = 11
OVERHEATING = "COOLANT TEMPERATURE indicator indicates engine overheating."


def run_until_approval(script_llm: object, replies: list[object]) -> list[dict]:
    """Events of the scripted demo diagnosis, from the start to the approval pause."""
    script_llm(*replies)
    return list(api.start_run(REQUEST, "view"))


def test_timeline_tells_what_each_node_did(
    script_llm: object, candidates: list[dict], runtime: Path, diagnosis_replies: list[object]
) -> None:
    events = run_until_approval(script_llm, diagnosis_replies)
    lines = [(event["node"], describe_event(event, SYMPTOM_ID)) for event in events]
    by_node: dict[str, list[str]] = {}
    for node, line in lines:
        by_node.setdefault(node, []).append(line)
    assert by_node["intake"] == [
        f'Intent: diagnosis on GEN-03. Malfunction 11: "{OVERHEATING}" (similarity 0.71).'
    ]
    asks, concludes = by_node["diagnose_agent"]
    assert asks == (
        "Asks for lookup_fault_table(symptom_id=11), asset_stats(asset_id='GEN-03'), "
        "query_incidents(asset_id='GEN-03')."
    )
    assert (
        concludes == "Hypotheses: Loose fan belt 0.8 · Low coolant level 0.3 (diagnosis confirmed)."
    )
    tools = by_node["diagnose_tools"][0]
    assert tools.startswith("Fault table: 5 steps · statistics:")
    assert "open WO-0115 (Loose fan belt)" in tools
    assert 'for this malfunction "Coolant topped up" ×3' in tools
    assert by_node["planner"] == [
        'Order: 5 Loose fan belt → 2 Low coolant level. Planner: "Belt first: open WO-0115."'
    ]
    belt, coolant = by_node["executor"]
    assert belt.endswith("Priority high (open incident WO-0115).")
    assert coolant == (
        "Step 2 (Low coolant level): awaiting part; parts Antifreeze (MIL-A-46153): out of "
        "stock (10 days); done by operator."
    )
    assert by_node["validate"] == ["Manual pages, parts and safety warnings checked: no error."]
    assert lines[-1] == ("human_approval", PAUSED)


def test_waiting_hints_name_the_next_node(
    script_llm: object, candidates: list[dict], runtime: Path, diagnosis_replies: list[object]
) -> None:
    hints = [waiting_hint(event) for event in run_until_approval(script_llm, diagnosis_replies)]
    assert hints[:4] == [
        "diagnose_agent: choosing the tools to call",
        "diagnose_tools: running the tools",
        "diagnose_agent: reading the results (ranking hypotheses takes longest)",
        "planner: ordering the fault-table steps",
    ]
    assert hints[-1] == ""
    assert waiting_hint({"node": "human_approval", "update": {"approval": "reject"}}).startswith(
        "planner"
    )


def test_plan_rows_keep_the_manual_reference(
    script_llm: object, candidates: list[dict], runtime: Path, diagnosis_replies: list[object]
) -> None:
    plan = run_until_approval(script_llm, diagnosis_replies)[-1]["interrupt_value"]["plan"]
    assert plan_order(plan) == "5 Loose fan belt → 2 Low coolant level"
    belt = plan_rows(plan)[0]
    assert belt["Manual"] == "WP 0009 p. 77, fault-table step 5"
    assert (belt["Parts"], belt["Status"]) == ("Fan belt: in stock", "ready")


def test_graph_colours_the_visited_and_the_last_node_and_keeps_the_main_path() -> None:
    edges = [
        ("__start__", "intake", False),
        ("intake", "diagnose_agent", True),
        ("validate", "planner", True),
        ("intake", "handoff_to_expert", True),
    ]
    dot = graph_dot(edges, ["intake", "diagnose_agent"], "diagnose_agent")
    assert '"intake" [fillcolor="#E9E5FB"];' in dot
    assert '"diagnose_agent" [fillcolor="#FFC857"];' in dot
    assert '"__start__" [fillcolor="white", shape=oval];' in dot
    assert '"intake" -> "diagnose_agent" [style=dashed, weight=10];' in dot
    assert '"validate" -> "planner" [style=dashed, constraint=false];' in dot
    assert '"intake" -> "handoff_to_expert" [style=dashed];' in dot
    assert '{ rank=same; "create_work_order"; "handoff_to_expert"; }' in dot
    assert '"handoff_to_expert" -> "create_work_order" [style=invis];' in dot
    assert 'size="4.6,4.3!"; ratio=fill;' in dot


def test_work_order_headings_are_demoted() -> None:
    assert demote_headings("# Work order WO-0130\n\n## Plan\ntext") == (
        "### Work order WO-0130\n\n#### Plan\ntext"
    )
