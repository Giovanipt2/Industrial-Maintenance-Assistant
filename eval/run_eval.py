"""Run the evaluation scenarios end to end on one model and report expected against observed.

Each scenario of eval/scenarios.jsonl is a technician message, the supervisor's decisions
at the approval pauses and the expected outcome. Runs go through the public agent API
(start_run, resume_run, get_result) in a fresh runtime folder under
data/runtime/eval/<model>/, so the real work orders and checkpoints are not touched.
Needs Ollama; run one model per process.
"""

import argparse
import json
import shutil
import time
from pathlib import Path

from industrial_maintenance_assistant import config
from industrial_maintenance_assistant.agent import api

SCENARIOS_JSONL = Path(__file__).resolve().parent / "scenarios.jsonl"
EVAL_RUNTIME_DIR = config.RUNTIME_DIR / "eval"
SUPERVISOR = "M. Dupont"
ANSWER_PREVIEW_CHARS = 400
# Expectations checked as "the expected text is part of the observed text".
TEXT_KEYS = ("reason", "answer_has")


def load_scenarios(tags: list[str] | None, ids: list[str] | None) -> list[dict]:
    """Read the scenarios, keeping those with one of the tags and one of the ids (if given)."""
    with SCENARIOS_JSONL.open(encoding="utf-8") as file:
        scenarios = [json.loads(line) for line in file if line.strip()]
    if tags:
        scenarios = [s for s in scenarios if set(tags) & set(s["tags"])]
    if ids:
        scenarios = [s for s in scenarios if s["id"] in ids]
    return scenarios


def use_fresh_runtime(model: str) -> None:
    """Point checkpoints and work orders to an empty folder of this model's run."""
    run_dir = EVAL_RUNTIME_DIR / model.replace(":", "_")
    shutil.rmtree(run_dir, ignore_errors=True)
    run_dir.mkdir(parents=True)
    config.CHECKPOINT_DB = run_dir / "checkpoints.db"
    config.WORK_ORDERS_DIR = run_dir / "work_orders"
    config.WORK_ORDERS_DB = run_dir / "work_orders.db"


def timed_events(events: object, timings: list[tuple[str, float]]) -> dict:
    """Consume a stream of events, record each node's wall time, return the last event."""
    last, start = {}, time.perf_counter()
    for event in events:
        now = time.perf_counter()
        timings.append((event["node"], round(now - start, 2)))
        last, start = event, now
    return last


def run_scenario(scenario: dict, thread_id: str) -> dict:
    """Run one scenario: start, then give each scripted decision at an approval pause."""
    timings: list[tuple[str, float]] = []
    plans: list[list[int]] = []
    decisions = list(scenario["decisions"])
    started = time.perf_counter()
    event = timed_events(api.start_run(scenario["message"], thread_id), timings)
    while event.get("node") == api.APPROVAL_NODE and decisions:
        plans.append([step["fault_step"] for step in event["interrupt_value"]["plan"]])
        decision = {**decisions.pop(0), "approver": SUPERVISOR}
        event = timed_events(api.resume_run(thread_id, decision), timings)
    result = api.get_result(thread_id)
    wall_s = round(time.perf_counter() - started, 1)
    return {"result": result, "plans": plans, "timings": timings, "wall_s": wall_s}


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


def print_run(label: str, scenario: dict, run: dict, failures: list[str]) -> None:
    """Print one run: verdict, failures, outcome, tool calls, node times and answer."""
    result = run["result"]
    verdict = "PASS" if not failures else "FAIL"
    print(f"\n=== {label} {verdict} | {scenario['message']}")
    for failure in failures:
        print(f"  ! {failure}")
    print(
        f"  status={result['status']} wo={result['work_order_id']} "
        f"priority={result['priority']} llm_calls={result['llm_calls']} "
        f"agent_s={result['elapsed_s']} wall_s={run['wall_s']}"
    )
    causes = [f"{h['cause']} ({h['confidence']})" for h in result["hypotheses"]]
    print(f"  hypotheses: {'; '.join(causes) or '-'}")
    print(f"  plans shown to the supervisor: {run['plans'] or '-'}")
    calls = [f"{c['name']}({c['args']})" for c in result["tool_calls"]]
    print(f"  tool calls: {', '.join(calls) or '-'}")
    print(f"  node times (s): {', '.join(f'{node} {s}' for node, s in run['timings'])}")
    answer = (result["final_answer"] or "").strip()
    print("  answer: " + answer[:ANSWER_PREVIEW_CHARS].replace("\n", "\n          "))


def print_summary(model: str, outcomes: list[tuple[dict, dict, list[str]]]) -> None:
    """Print the passes of each scenario over its repeats and the mean time of each node."""
    print(f"\n=== Summary {model}")
    by_scenario: dict[str, list[dict]] = {}
    for scenario, run, failures in outcomes:
        by_scenario.setdefault(scenario["id"], []).append({"run": run, "ok": not failures})
    for scenario_id, runs in by_scenario.items():
        passes = sum(r["ok"] for r in runs)
        walls = [r["run"]["wall_s"] for r in runs]
        print(
            f"  {scenario_id:<5} {passes}/{len(runs)} pass  "
            f"wall {min(walls):5.1f}-{max(walls):5.1f} s"
        )
    by_node: dict[str, list[float]] = {}
    for _, run, _ in outcomes:
        for node, seconds in run["timings"]:
            by_node.setdefault(node, []).append(seconds)
    for node, times in sorted(by_node.items()):
        mean = sum(times) / len(times)
        print(f"  {node:<18} n={len(times):>3}  mean={mean:5.2f} s  max={max(times):5.2f} s")


def main() -> None:
    """Run the selected scenarios on one model and print the report."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", default=config.LLM_MODEL, help="Ollama chat model.")
    parser.add_argument("--tags", nargs="*", help="Keep scenarios with one of these tags.")
    parser.add_argument("--ids", nargs="*", help="Keep these scenario ids, e.g. D1 D5a.")
    parser.add_argument("--repeat", type=int, default=1, help="Runs of each scenario.")
    args = parser.parse_args()
    config.LLM_MODEL = args.model
    use_fresh_runtime(args.model)
    outcomes = []
    for scenario in load_scenarios(args.tags, args.ids):
        for repeat in range(1, args.repeat + 1):
            label = f"{scenario['id']}#{repeat}"
            run = run_scenario(scenario, label)
            failures = check(scenario["expect"], observe(run))
            print_run(label, scenario, run, failures)
            outcomes.append((scenario, run, failures))
    print_summary(args.model, outcomes)


if __name__ == "__main__":
    main()
