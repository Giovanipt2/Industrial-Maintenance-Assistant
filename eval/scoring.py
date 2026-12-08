"""Scoring of evaluation runs: expectations checked per scenario and the metrics of §7.

Pure functions over the result of agent.api.get_result and a scenario of
eval/scenarios.jsonl; run_eval.py calls them, report.py formats their summary.
"""

import json
import re

# Expectations checked as "the expected text is part of the observed text".
TEXT_KEYS = ("reason", "answer_has")
NUMBER_WORDS = {
    1: "one",
    2: "two",
    3: "three",
    4: "four",
    5: "five",
    6: "six",
    7: "seven",
    8: "eight",
    9: "nine",
    10: "ten",
}
TOP_K = 3
# The final answer of a work order: the LLM's opening, then this marker and the plan.
WORK_ORDER_MARKER = "\n\nWork order "
# Metrics of the summary, in the order of the report: (key, label).
RATE_METRICS = (
    ("checks", "Runs passing all their checks"),
    ("symptom", "Malfunction identified (diagnoses)"),
    ("top1", "Diagnosis accuracy top-1"),
    ("top3", "Diagnosis accuracy top-3"),
    ("history_exact", "History questions exact match"),
    ("manual_wp", "Manual questions citing the expected WP"),
    ("handoff", "Hand-off recall: out-of-manual cases handed off"),
    ("handoff_precision", "Hand-off precision: hand-offs that were due"),
    ("false_handoff", "False hand-offs: in-manual cases handed off (lower is better)"),
    ("comment", "Supervisor comments followed by the revised plan"),
    ("work_order_approval", "Work orders only with an approval"),
    ("tools", "Tool selection accuracy"),
)
# Metrics of the intake alone on the symptom calibration texts, in the order of the report.
MATCHING_METRICS = (
    ("handoff", "Intake: out-of-manual texts given no malfunction (recall)"),
    ("handoff_precision", "Intake: texts given no malfunction that are out of the manual"),
    ("false_handoff", "Intake: in-manual texts given no malfunction (lower is better)"),
    ("symptom", "Intake: in-manual texts given the right malfunction"),
)


def observe(run: dict) -> dict:
    """The facts of a run that the scenarios' expectations are checked against."""
    result, plans = run["result"], run["plans"]
    hypotheses = result["hypotheses"]
    return {
        "status": result["status"],
        "symptom": result["symptom"],
        "top_cause": hypotheses[0]["cause"] if hypotheses else None,
        "priority": result["priority"],
        "revised_first_step": plans[1][0] if len(plans) > 1 and plans[1] else None,
        "reason": result["escalation_reason"],
        "answer_has": result["final_answer"] or "",
    }


def check(expect: dict, observed: dict) -> list[str]:
    """Return the failed expectations as 'key: expected X, got Y' lines."""
    failures = []
    for key, wanted in expect.items():
        got = observed[key]
        if key in TEXT_KEYS:
            passed = isinstance(got, str) and wanted in got
        else:
            passed = got == wanted
        if not passed:
            shown = got if key != "answer_has" else "(see answer)"
            failures.append(f"{key}: expected {wanted!r}, got {shown!r}")
    return failures


def number_in_text(number: int | float, text: str) -> bool:
    """Tell whether a number appears in a text, as digits (not inside a longer number) or a word.

    Example:
        number_in_text(3, "It overheated 3 times") is True; number_in_text(3, "WP 0013") is False.
    """
    digits = f"{number:g}" if isinstance(number, float) else str(number)
    if re.search(rf"(?<![\d.]){re.escape(digits)}(?![\d]|\.\d)", text):
        return True
    word = NUMBER_WORDS.get(number) if isinstance(number, int) else None
    return bool(word and re.search(rf"\b{word}\b", text, flags=re.IGNORECASE))


def score_run(scenario: dict, run: dict, symptom_titles: dict[int, str]) -> dict:
    """Score one run against the scenario's gold answers; None means "does not apply".

    Args:
        scenario: A scenario of eval/scenarios.jsonl, with its optional "gold" block.
        run: {result (get_result), plans, failures} of one run of the scenario.
        symptom_titles: Malfunction titles of the manual, by symptom_id.

    Returns:
        Booleans or None for: checks, symptom, top1, top3, history_exact, manual_wp,
        handoff (a hand-off case was handed off), false_handoff (any other case was),
        comment, work_order_approval, tools.
    """
    gold, result = scenario.get("gold", {}), run["result"]
    called = {call["name"] for call in result["tool_calls"]}
    steps = [h["step"] for h in result["hypotheses"]][:TOP_K]
    scores = {"checks": not run["failures"]}
    if "cause_step" in gold:
        symptom_ok = result["symptom"] == symptom_titles.get(gold["symptom_id"])
        scores |= {
            "symptom": symptom_ok,
            "top1": symptom_ok and steps[:1] == [gold["cause_step"]],
            "top3": symptom_ok and gold["cause_step"] in steps,
        }
    if "number" in gold:
        scores["history_exact"] = number_in_text(gold["number"], result["final_answer"] or "")
    if "wp" in gold:
        scores["manual_wp"] = f"WP {gold['wp']}" in (result["final_answer"] or "")
    escalated = result["status"] == "escalated"
    if "handoff" in scenario["tags"]:
        scores["handoff"] = escalated
    else:
        scores["false_handoff"] = escalated
    if "comment_follow" in gold:
        revised = run["plans"][1] if len(run["plans"]) > 1 else []
        scores["comment"] = comment_followed(gold["comment_follow"], revised)
    approved = any(d["decision"] == "approve" for d in scenario["decisions"])
    if scenario["decisions"] or result["work_order_id"]:
        written = result["work_order_id"] is not None
        scores["work_order_approval"] = written == (approved and result["approval"] == "approve")
    scores["tools"] = _tools_ok(gold, called)
    return scores


def comment_followed(rule: dict, revised: list[int]) -> bool:
    """Whether a revised plan (fault-table step numbers) follows the supervisor's comment.

    Args:
        rule: What the comment asks: "first" (the step to start with) and/or "skip" (steps
            to leave out).
        revised: The plan proposed after the rejection; empty if there was none.
    """
    if not revised:
        return False
    first_ok = "first" not in rule or revised[0] == rule["first"]
    return first_ok and not set(rule.get("skip", [])) & set(revised)


def _tools_ok(gold: dict, called: set[str]) -> bool | None:
    """Whether the tools called match the gold: all of tools_all, one of tools_any, or none."""
    if gold.get("tools_none"):
        return not called
    if "tools_all" not in gold and "tools_any" not in gold:
        return None
    has_all = set(gold.get("tools_all", [])) <= called
    has_any = not gold.get("tools_any") or bool(set(gold["tools_any"]) & called)
    return has_all and has_any


def llm_text(result: dict) -> str:
    """The part of the final answer written by the LLM, without the parts written in code.

    For a question, the answer before its source line; for a work order, the opening before
    the plan; otherwise "" (hand-offs and cancellations are templates).
    """
    answer = result["final_answer"] or ""
    if result["status"] == "answered":
        return re.split(r"\n\n(?:Sources:|Checked, no source found:|No tool was called)", answer)[0]
    if result["status"] == "completed":
        return answer.split(WORK_ORDER_MARKER)[0]
    return ""


def run_facts(result: dict, request: str) -> list[str]:
    """The facts the code gives the LLM to write a work order's opening (respond).

    The request, the hypotheses and the prepared plan: with the tool results, they are what
    the opening may rest on. Empty for runs without an approved plan.
    """
    if result["status"] != "completed":
        return []
    facts = [f"Technician's request: {request}"]
    for rank, h in enumerate(result["hypotheses"], start=1):
        evidence = ", ".join(h.get("evidence", [])) or "none"
        facts.append(
            f"Hypothesis {rank}: {h['cause']} (fault-table step {h['step']}, confidence "
            f"{h['confidence']}; evidence: {evidence})."
        )
    for step in result["plan"]:
        parts = "; ".join(_part_text(part) for part in step.get("parts_status", [])) or "none"
        facts.append(
            f"Plan step {step['step']} (fault-table step {step['fault_step']}): "
            f"{step['test_or_inspection']} {step['action']} Done by: {step.get('done_by')}. "
            f"Parts: {parts}. Status: {step.get('status')}. Manual: WP {step['wp']} p. "
            f"{step['page']}."
        )
    return facts


def _part_text(part: dict) -> str:
    """Stock of one part in words."""
    if part["in_stock"]:
        return f"{part['item']} in stock"
    return f"{part['item']} out of stock (lead time {part['lead_time_days']} days)"


def evidence_texts(evidence: list[dict]) -> list[str]:
    """The tool results of a run as distinct texts, the contexts the answer must rest on."""
    texts = [_evidence_text(record) for record in evidence]
    return list(dict.fromkeys(text for text in texts if text))


def _evidence_text(record: dict) -> str:
    """One evidence record (agent/evidence.py) as a sentence."""
    source = record["source"]
    if source == "manual":
        return f"WP {record['wp']} p. {record['page']} ({record['wp_title']}): {record['text']}"
    if source == "fault_table":
        return (
            f"Fault table, symptom {record['symptom_id']}, step {record['step']}: cause "
            f"{record['cause']}, done by {record['level']}, WP {record['wp']} p. {record['page']}."
        )
    if source == "incidents":
        return (
            f"{record['incident_id']} on {record['date']}, {record['asset_id']}: symptom "
            f"{record['symptom_id']}, cause {record['cause']}, action {record['action']}, "
            f"work order {record['wo_id']}, resolved {record['resolved']}."
        )
    if source == "asset_stats":
        stats = {k: v for k, v in record.items() if k not in ("source", "asset_id")}
        return f"Statistics of {record['asset_id']}: {json.dumps(stats)}"
    return ""


def retrieval_hit(chunks: list[dict], expected_wp: str, expected_pages: list[int]) -> dict:
    """Whether the retrieved chunks contain the expected work package and one expected page."""
    pages = {page for chunk in chunks for page in chunk.get("pages", [chunk["page"]])}
    return {
        "wp": any(chunk["wp"] == expected_wp for chunk in chunks),
        "page": bool(pages & set(expected_pages)),
    }


def rate(values: list[bool | None]) -> dict:
    """Share of True among the values that apply (None is skipped)."""
    applied = [value for value in values if value is not None]
    passed = sum(applied)
    share = round(passed / len(applied), 3) if applied else None
    return {"passed": passed, "n": len(applied), "rate": share}


def route_of(scenario: dict) -> str:
    """The route a scenario exercises: diagnosis, question or hand-off."""
    tags = set(scenario["tags"])
    if "handoff" in tags:
        return "handoff"
    if tags & {"history_question", "manual_question"}:
        return "question"
    return "diagnosis"


def handoff_precision(records: list[dict]) -> dict:
    """Among the runs handed off, the share that were hand-off cases."""
    return rate([r["route"] == "handoff" for r in records if r["status"] == "escalated"])


def stability(records: list[dict]) -> dict:
    """How steady each scenario is over its repeated runs, judged on all its checks.

    Returns:
        {k, pass_at_k (scenarios passing at least once), pass_all_k (scenarios passing
        every time), flaky (ids passing sometimes), always_fail (ids never passing)}.
    """
    checks: dict[str, list[bool]] = {}
    for record in records:
        checks.setdefault(record["id"], []).append(record["scores"]["checks"])
    runs = list(checks.values())
    return {
        "k": min((len(values) for values in runs), default=0),
        "pass_at_k": rate([any(values) for values in runs]),
        "pass_all_k": rate([all(values) for values in runs]),
        "flaky": sorted(i for i, values in checks.items() if any(values) and not all(values)),
        "always_fail": sorted(i for i, values in checks.items() if not any(values)),
    }


def matching_scores(items: list[dict]) -> dict:
    """The intake's malfunction choice on calibration texts, as hand-off decisions.

    A text given no malfunction is handed off ("Symptom not in the manual").

    Args:
        items: One dict per text with expected (symptom_id, None if out of the manual)
            and picked (the intake's symptom_id, None if none).

    Returns:
        {metric: {passed, n, rate}} for the keys of MATCHING_METRICS.
    """
    inside = [i for i in items if i["expected"] is not None]
    return {
        "handoff": rate([i["picked"] is None for i in items if i["expected"] is None]),
        "handoff_precision": rate([i["expected"] is None for i in items if i["picked"] is None]),
        "false_handoff": rate([i["picked"] is None for i in inside]),
        "symptom": rate([i["picked"] == i["expected"] for i in inside]),
    }


def summarize(records: list[dict]) -> dict:
    """The metrics of §7 over scored runs, their stability, and latency per route.

    Args:
        records: One dict per run with id, status, scores, route, elapsed_s and llm_calls.

    Returns:
        {rates: {metric: {passed, n, rate}}, stability: see stability(), routes: {route:
        {runs, mean_s, max_s, mean_llm_calls}}}.
    """
    rates = {key: rate([r["scores"].get(key) for r in records]) for key, _ in RATE_METRICS}
    rates["handoff_precision"] = handoff_precision(records)
    routes: dict[str, dict] = {}
    for route in ("diagnosis", "question", "handoff"):
        runs = [r for r in records if r["route"] == route]
        if not runs:
            continue
        seconds = [r["elapsed_s"] for r in runs]
        routes[route] = {
            "runs": len(runs),
            "mean_s": round(sum(seconds) / len(runs), 1),
            "max_s": round(max(seconds), 1),
            "mean_llm_calls": round(sum(r["llm_calls"] for r in runs) / len(runs), 1),
        }
    return {"rates": rates, "stability": stability(records), "routes": routes}
