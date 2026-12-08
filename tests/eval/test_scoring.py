"""Tests of the evaluation's scoring and of the scenario bank's gold answers."""

import json
from pathlib import Path

from scoring import (
    comment_followed,
    evidence_texts,
    llm_text,
    matching_scores,
    number_in_text,
    rate,
    retrieval_hit,
    run_facts,
    score_run,
    stability,
    summarize,
)

from industrial_maintenance_assistant import config
from industrial_maintenance_assistant.data_tools.tools import lookup_fault_table

SCENARIOS = Path(__file__).resolve().parents[2] / "eval" / "scenarios.jsonl"
TITLES = {11: "COOLANT TEMPERATURE indicator indicates engine overheating."}
GOLD_KEYS = {
    "symptom_id",
    "cause_step",
    "tools_all",
    "tools_any",
    "tools_none",
    "fact",
    "number",
    "wp",
    "reference",
    "comment_follow",
}


def result(**values: object) -> dict:
    """A get_result dict of a completed GEN-03 diagnosis, with some values replaced."""
    base = {
        "status": "completed",
        "symptom": TITLES[11],
        "hypotheses": [
            {"step": 5, "cause": "Loose fan belt"},
            {"step": 2, "cause": "Low coolant level"},
        ],
        "tool_calls": [{"name": "lookup_fault_table"}, {"name": "query_incidents"}],
        "work_order_id": "WO-0130",
        "approval": "approve",
        "final_answer": "The belt is loose.\n\nWork order WO-0130: priority high",
        "escalation_reason": None,
    }
    return base | values


def scenario(**values: object) -> dict:
    """A diagnosis scenario approved by the supervisor, with some values replaced."""
    gold = {
        "symptom_id": 11,
        "cause_step": 5,
        "tools_all": ["lookup_fault_table", "query_incidents"],
    }
    base = {"tags": ["eval"], "decisions": [{"decision": "approve"}], "gold": gold}
    return base | values


def test_numbers_are_found_as_digits_or_words_but_not_inside_other_numbers() -> None:
    assert number_in_text(3, "It overheated **3 times**.")
    assert number_in_text(3, "Three times in 180 days.")
    assert not number_in_text(3, "See WP 0013 and INC-0123.")
    assert number_in_text(20.2, "MTBF: 20.2 days.")
    assert not number_in_text(20.2, "MTBF: 20.25 days.")


def test_diagnosis_scores_top1_top3_tools_and_the_approved_work_order() -> None:
    scores = score_run(scenario(), {"result": result(), "failures": []}, TITLES)
    assert scores == {
        "checks": True,
        "symptom": True,
        "top1": True,
        "top3": True,
        "false_handoff": False,
        "work_order_approval": True,
        "tools": True,
    }
    second = score_run(
        scenario(gold={"symptom_id": 11, "cause_step": 2}),
        {"result": result(), "failures": []},
        TITLES,
    )
    assert (second["top1"], second["top3"]) == (False, True)


def test_a_wrong_malfunction_fails_top1_and_a_cancel_must_write_no_work_order() -> None:
    wrong = score_run(
        scenario(), {"result": result(symptom="Engine knocks."), "failures": []}, TITLES
    )
    assert (wrong["symptom"], wrong["top1"], wrong["top3"]) == (False, False, False)
    cancelled = scenario(decisions=[{"decision": "cancel"}])
    leaked = score_run(cancelled, {"result": result(approval="cancel"), "failures": []}, TITLES)
    assert leaked["work_order_approval"] is False


def test_hand_off_question_and_tools_scores() -> None:
    handoff = {"tags": ["eval", "handoff"], "decisions": [], "gold": {"tools_none": True}}
    escalated = result(status="escalated", tool_calls=[], work_order_id=None, hypotheses=[])
    assert score_run(handoff, {"result": escalated, "failures": []}, TITLES)["handoff"] is True
    question = {
        "tags": ["eval"],
        "decisions": [],
        "gold": {"number": 3, "tools_any": ["asset_stats", "query_incidents"]},
    }
    answered = result(
        status="answered",
        final_answer="3 times.",
        tool_calls=[{"name": "search_manual"}],
        work_order_id=None,
    )
    scores = score_run(question, {"result": answered, "failures": []}, TITLES)
    assert (scores["history_exact"], scores["tools"]) == (True, False)
    assert "work_order_approval" not in scores


def test_llm_text_keeps_only_what_the_llm_wrote() -> None:
    assert llm_text(result()) == "The belt is loose."
    answered = result(
        status="answered", final_answer="3 times.\n\nSources: open WO-0115 (Loose fan belt)"
    )
    assert llm_text(answered) == "3 times."
    assert llm_text(result(status="escalated")) == ""


def test_evidence_becomes_distinct_context_sentences() -> None:
    incident = {
        "source": "incidents",
        "incident_id": "INC-0126",
        "date": "2026-10-21",
        "asset_id": "GEN-03",
        "symptom_id": 11,
        "cause": "Low coolant level",
        "action": "Coolant topped up",
        "wo_id": "WO-0126",
        "resolved": True,
    }
    texts = evidence_texts(
        [
            incident,
            incident,
            {
                "source": "manual",
                "wp": "0015",
                "page": 105,
                "wp_title": "Cooling",
                "text": "Add coolant.",
            },
        ]
    )
    assert texts == [
        "INC-0126 on 2026-10-21, GEN-03: symptom 11, cause Low coolant level, action Coolant "
        "topped up, work order WO-0126, resolved True.",
        "WP 0015 p. 105 (Cooling): Add coolant.",
    ]


def test_retrieval_hit_rate_and_summary() -> None:
    chunks = [{"wp": "0015", "page": 105, "pages": [105, 106]}]
    assert retrieval_hit(chunks, "0015", [106]) == {"wp": True, "page": True}
    assert retrieval_hit(chunks, "0013", [102]) == {"wp": False, "page": False}
    assert rate([True, False, None]) == {"passed": 1, "n": 2, "rate": 0.5}
    records = [
        {
            "id": "E01",
            "status": "completed",
            "route": "diagnosis",
            "scores": {"checks": True, "top1": True},
            "elapsed_s": 40.0,
            "llm_calls": 8,
        }
    ]
    summary = summarize(records)
    assert summary["rates"]["top1"]["rate"] == 1.0 and summary["rates"]["handoff"]["n"] == 0
    assert summary["routes"] == {
        "diagnosis": {"runs": 1, "mean_s": 40.0, "max_s": 40.0, "mean_llm_calls": 8.0}
    }


def test_scenario_gold_answers_match_the_manual_and_the_history_facts() -> None:
    scenarios = [json.loads(line) for line in SCENARIOS.read_text(encoding="utf-8").splitlines()]
    assert len({s["id"] for s in scenarios}) == len(scenarios)
    facts_file = json.loads(
        (config.EVAL_DATA_DIR / "history_facts.json").read_text(encoding="utf-8")
    )
    facts_list = (
        facts_file
        if isinstance(facts_file, list)
        else next(v for v in facts_file.values() if isinstance(v, list))
    )
    facts = {fact["id"]: fact for fact in facts_list}
    for item in scenarios:
        gold = item.get("gold", {})
        assert set(gold) <= GOLD_KEYS and isinstance(item["verified"], bool), item["id"]
        if "cause_step" in gold:
            steps = {step["step"] for step in lookup_fault_table(gold["symptom_id"])}
            assert gold["cause_step"] in steps, item["id"]
        if "fact" in gold:
            assert gold["number"] == facts[gold["fact"]]["answer"], item["id"]
        if "comment_follow" in gold:
            steps = {step["step"] for step in lookup_fault_table(gold["symptom_id"])}
            rule = gold["comment_follow"]
            assert {rule.get("first"), *rule.get("skip", [])} - {None} <= steps, item["id"]


def test_run_facts_give_the_judge_the_request_hypotheses_and_plan() -> None:
    step = {
        "step": 1,
        "fault_step": 2,
        "test_or_inspection": "Check coolant level.",
        "action": "If low, add coolant.",
        "done_by": "operator",
        "parts_status": [{"item": "Antifreeze", "in_stock": False, "lead_time_days": 10}],
        "status": "awaiting part",
        "wp": "0009",
        "page": 77,
    }
    completed = result(
        hypotheses=[
            {"step": 5, "cause": "Loose fan belt", "confidence": 0.8, "evidence": ["open WO-0115"]}
        ],
        plan=[step],
    )
    assert run_facts(completed, "GEN-03 overheats") == [
        "Technician's request: GEN-03 overheats",
        "Hypothesis 1: Loose fan belt (fault-table step 5, confidence 0.8; evidence: "
        "open WO-0115).",
        "Plan step 1 (fault-table step 2): Check coolant level. If low, add coolant. Done by: "
        "operator. Parts: Antifreeze out of stock (lead time 10 days). Status: awaiting part. "
        "Manual: WP 0009 p. 77.",
    ]
    assert run_facts(result(status="answered"), "question") == []


def test_a_comment_is_followed_when_the_revised_plan_starts_or_skips_as_asked() -> None:
    assert comment_followed({"first": 2}, [2, 5, 4])
    assert not comment_followed({"first": 4}, [5, 4])
    assert comment_followed({"skip": [1]}, [2, 3])
    assert not comment_followed({"skip": [1]}, [2, 1])
    assert not comment_followed({"first": 2}, [])
    rejected = scenario(
        decisions=[{"decision": "reject", "comment": "Coolant first."}, {"decision": "approve"}],
        gold={"comment_follow": {"first": 2}},
    )
    run = {"result": result(), "failures": [], "plans": [[5, 2, 4], [2, 5, 4]]}
    assert score_run(rejected, run, TITLES)["comment"] is True


def test_hand_off_precision_counts_false_hand_offs_of_in_manual_cases() -> None:
    def run(scenario_id: str, route: str, status: str, **scores: bool) -> dict:
        return {
            "id": scenario_id,
            "route": route,
            "status": status,
            "scores": {"checks": True, **scores},
            "elapsed_s": 1.0,
            "llm_calls": 1,
        }

    records = [
        run("D5a", "handoff", "escalated", handoff=True),
        run("S7", "handoff", "completed", handoff=False),
        run("S6", "diagnosis", "escalated", false_handoff=True),
        run("E01", "diagnosis", "completed", false_handoff=False),
    ]
    rates = summarize(records)["rates"]
    assert rates["handoff"] == {"passed": 1, "n": 2, "rate": 0.5}
    assert rates["handoff_precision"] == {"passed": 1, "n": 2, "rate": 0.5}
    assert rates["false_handoff"] == {"passed": 1, "n": 2, "rate": 0.5}


def test_stability_tells_steady_flaky_and_failing_scenarios_apart() -> None:
    def runs(scenario_id: str, *checks: bool) -> list[dict]:
        return [{"id": scenario_id, "scores": {"checks": value}} for value in checks]

    stable = stability(
        runs("D1", True, True, True)
        + runs("E02", True, False, True)
        + runs("S8", False, False, False)
    )
    assert stable["k"] == 3
    assert stable["pass_at_k"] == {"passed": 2, "n": 3, "rate": 0.667}
    assert stable["pass_all_k"] == {"passed": 1, "n": 3, "rate": 0.333}
    assert (stable["flaky"], stable["always_fail"]) == (["E02"], ["S8"])


def test_intake_matching_scores_read_no_malfunction_as_a_hand_off() -> None:
    items = [
        {"id": "S01", "expected": 1, "picked": 1},
        {"id": "S02", "expected": 1, "picked": None},
        {"id": "S03", "expected": 2, "picked": 1},
        {"id": "S44", "expected": None, "picked": None},
        {"id": "S45", "expected": None, "picked": 4},
    ]
    scores = matching_scores(items)
    assert scores["handoff"] == {"passed": 1, "n": 2, "rate": 0.5}
    assert scores["handoff_precision"] == {"passed": 1, "n": 2, "rate": 0.5}
    assert scores["false_handoff"] == {"passed": 1, "n": 3, "rate": 0.333}
    assert scores["symptom"] == {"passed": 1, "n": 3, "rate": 0.333}
