"""Run the agent's verification scenarios end to end on one model and print what it did.

Each scenario is a technician message and, for a diagnosis, the supervisor's decisions at
the approval pauses. Runs go through the public API (start_run, resume_run, get_result) in
a fresh runtime folder under data/runtime/scenarios/, so the real work orders and
checkpoints are not touched. Needs Ollama; run one model per process.
"""

import argparse
import shutil
import time

from industrial_maintenance_assistant import config
from industrial_maintenance_assistant.agent import api

SUPERVISOR = "M. Dupont"
APPROVE = {"decision": "approve", "approver": SUPERVISOR}
COOLANT_FIRST = "Do the coolant check first, the operator can do it now."
AIR_INTAKE_FIRST = "Check the air intake (step 4) before the fan belt."
OVERHEATING = "GEN-03 is overheating again, temperature light after 2 h under load"
SCENARIOS_DIR = config.RUNTIME_DIR / "scenarios"
ANSWER_PREVIEW_CHARS = 600

# expect: keys of observe() and their expected values; "revised_first_step" is the
# fault-table step that the plan shown after the rejection starts with.
SCENARIOS = [
    {
        "id": "S1",
        "message": OVERHEATING,
        "decisions": [{"decision": "reject", "comment": COOLANT_FIRST, "approver": SUPERVISOR}],
        "expect": {
            "status": "completed",
            "top_cause": "Loose fan belt",
            "priority": "high",
            "revised_first_step": 2,
        },
    },
    {
        "id": "S2",
        "message": "GEN-02: the access door latch is broken",
        "expect": {"status": "escalated", "reason": "Symptom not in the manual"},
    },
    {
        "id": "S3",
        "message": "How many times has GEN-03 overheated in the last 180 days?",
        "expect": {"status": "answered", "answer_has": "3"},
    },
    {
        "id": "S4",
        "message": "How do I add coolant to the generator?",
        "expect": {"status": "answered", "answer_has": "WP 0015"},
    },
    {
        "id": "S5",
        "message": "GEN-05 runs rough and misfires again",
        "expect": {
            "status": "completed",
            "symptom": "Engine runs erratically or misfires.",
            "priority": "high",
        },
    },
    {
        "id": "S6",
        "message": "GEN-01 stopped suddenly under load",
        "expect": {"status": "completed", "symptom": "Engine stops suddenly."},
    },
    {
        "id": "S7",
        "message": "GEN-09 is overheating",
        "expect": {"status": "escalated", "reason": "Insufficient information"},
    },
    {
        "id": "S8",
        "message": OVERHEATING,
        "decisions": [{"decision": "reject", "comment": AIR_INTAKE_FIRST, "approver": SUPERVISOR}],
        "expect": {"status": "completed", "revised_first_step": 4},
    },
]


def use_fresh_runtime(model: str) -> None:
    """Point checkpoints and work orders to an empty folder of this model's run."""
    run_dir = SCENARIOS_DIR / model.replace(":", "_")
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


def run_scenario(scenario: dict) -> dict:
    """Run one scenario: start, answer each approval pause, then approve; observe the result."""
    thread_id, timings, plans = scenario["id"], [], []
    decisions = [*scenario.get("decisions", []), APPROVE]
    started = time.perf_counter()
    event = timed_events(api.start_run(scenario["message"], thread_id), timings)
    while event.get("node") == api.APPROVAL_NODE and decisions:
        plans.append([step["fault_step"] for step in event["interrupt_value"]["plan"]])
        event = timed_events(api.resume_run(thread_id, decisions.pop(0)), timings)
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
        if key in ("reason", "answer_has"):
            passed = isinstance(got, str) and wanted in got
        else:
            passed = got == wanted
        if not passed:
            shown = got if key != "answer_has" else "(see answer)"
            failures.append(f"{key}: expected {wanted!r}, got {shown!r}")
    return failures


def print_run(scenario: dict, run: dict, failures: list[str]) -> None:
    """Print one scenario's outcome, tool calls, timings and final answer."""
    result = run["result"]
    verdict = "PASS" if not failures else "FAIL"
    print(f"\n=== {scenario['id']} {verdict} | {scenario['message']}")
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
    """Print the pass count and the mean time of each node over all runs."""
    passed = sum(not failures for _, _, failures in outcomes)
    print(f"\n=== Summary {model}: {passed}/{len(outcomes)} scenarios pass")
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
    parser.add_argument(
        "--scenarios", nargs="*", help="Scenario ids to run (default: all), e.g. S1 S8."
    )
    args = parser.parse_args()
    config.LLM_MODEL = args.model
    use_fresh_runtime(args.model)
    selected = [s for s in SCENARIOS if not args.scenarios or s["id"] in args.scenarios]
    outcomes = []
    for scenario in selected:
        run = run_scenario(scenario)
        failures = check(scenario["expect"], observe(run))
        print_run(scenario, run, failures)
        outcomes.append((scenario, run, failures))
    print_summary(args.model, outcomes)


if __name__ == "__main__":
    main()
