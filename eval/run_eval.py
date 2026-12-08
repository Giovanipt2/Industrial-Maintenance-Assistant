"""Run the evaluation scenarios end to end on one model, score them and save the results.

Each scenario of eval/scenarios.jsonl is a technician message, the supervisor's decisions
at the approval pauses, the checks of its outcome and its gold answers. Runs go through the
public agent API in a fresh runtime folder (data/runtime/eval/<model>/), so the real work
orders are untouched. The intake alone is also run on the symptom calibration texts, and
search_manual on the retrieval gold set. Results go to eval/results/<model>.json and
eval/results/report.md; the RAGAS metrics are added afterwards by eval/ragas_eval.py.
Needs Ollama; one model per process.
"""

import argparse
import json
import shutil
import time
from datetime import date
from pathlib import Path

import pandas as pd
from report import RESULTS_DIR, write_report
from scoring import (
    MATCHING_METRICS,
    RATE_METRICS,
    check,
    evidence_texts,
    llm_text,
    matching_scores,
    observe,
    rate,
    retrieval_hit,
    route_of,
    run_facts,
    score_run,
    summarize,
)

from industrial_maintenance_assistant import config
from industrial_maintenance_assistant.agent import api, nodes
from industrial_maintenance_assistant.knowledge.search import search_manual

SCENARIOS_JSONL = Path(__file__).resolve().parent / "scenarios.jsonl"
RETRIEVAL_GOLD = config.EVAL_DATA_DIR / "retrieval_gold.jsonl"
SYMPTOM_CALIBRATION = config.EVAL_DATA_DIR / "symptom_match_calibration.jsonl"
EVAL_RUNTIME_DIR = config.RUNTIME_DIR / "eval"
SUPERVISOR = "M. Dupont"
RETRIEVAL_K = 3
DEFAULT_TAGS = ["eval"]


def read_jsonl(path: Path) -> list[dict]:
    """Read a JSON Lines file."""
    with path.open(encoding="utf-8") as file:
        return [json.loads(line) for line in file if line.strip()]


def load_scenarios(tags: list[str] | None, ids: list[str] | None) -> list[dict]:
    """Read the scenarios, keeping those with one of the tags and one of the ids (if given)."""
    scenarios = read_jsonl(SCENARIOS_JSONL)
    if tags:
        scenarios = [s for s in scenarios if set(tags) & set(s["tags"])]
    if ids:
        scenarios = [s for s in scenarios if s["id"] in ids]
    return scenarios


def symptom_titles() -> dict[int, str]:
    """Malfunction titles of the manual's fault table, by symptom_id."""
    faults = pd.read_csv(config.FAULTS_CSV)
    return {int(k): v for k, v in faults.groupby("symptom_id")["symptom"].first().items()}


def use_fresh_runtime(model: str) -> None:
    """Point checkpoints and work orders to an empty folder of this model's run."""
    run_dir = EVAL_RUNTIME_DIR / model.replace(":", "_")
    shutil.rmtree(run_dir, ignore_errors=True)
    run_dir.mkdir(parents=True)
    config.CHECKPOINT_DB = run_dir / "checkpoints.db"
    config.WORK_ORDERS_DIR = run_dir / "work_orders"
    config.WORK_ORDERS_DB = run_dir / "work_orders.db"


def run_scenario(scenario: dict, thread_id: str) -> dict:
    """Run one scenario: start, then give each scripted decision at an approval pause."""
    plans: list[list[int]] = []
    decisions = list(scenario["decisions"])
    started = time.perf_counter()
    event = list(api.start_run(scenario["message"], thread_id))[-1]
    while event.get("node") == api.APPROVAL_NODE and decisions:
        plans.append([step["fault_step"] for step in event["interrupt_value"]["plan"]])
        decision = {**decisions.pop(0), "approver": SUPERVISOR}
        event = list(api.resume_run(thread_id, decision))[-1]
    wall_s = round(time.perf_counter() - started, 1)
    return {"result": api.get_result(thread_id), "plans": plans, "wall_s": wall_s}


def record(scenario: dict, repeat: int, run: dict, titles: dict[int, str]) -> dict:
    """What the results file keeps of one run: outcome, scores, timing and texts."""
    run["failures"] = check(scenario["expect"], observe(run))
    result = run["result"]
    return {
        "id": scenario["id"],
        "label": run["label"],
        "repeat": repeat,
        "route": route_of(scenario),
        "status": result["status"],
        "failures": run["failures"],
        "scores": score_run(scenario, run, titles),
        "hypotheses": [
            {k: h[k] for k in ("step", "cause", "confidence")} for h in result["hypotheses"]
        ],
        "plans": run["plans"],
        "tool_calls": result["tool_calls"],
        "llm_calls": result["llm_calls"],
        "elapsed_s": result["elapsed_s"],
        "wall_s": run["wall_s"],
        "work_order_id": result["work_order_id"],
        "question": scenario["message"],
        "answer": llm_text(result),
        "reference": scenario.get("gold", {}).get("reference"),
        "contexts": evidence_texts(result["evidence"]) + run_facts(result, scenario["message"]),
    }


def evaluate_symptom_matching() -> dict:
    """Run the intake alone on the calibration texts and score its hand-off decisions.

    The texts name no machine: only the malfunction picked (or none) is used.
    """
    items = []
    for text in read_jsonl(SYMPTOM_CALIBRATION):
        picked = nodes.intake({"request": text["text"]}).get("symptom_id")
        items.append({"id": text["id"], "expected": text["expected_symptom_id"], "picked": picked})
    return {**matching_scores(items), "texts": items}


def evaluate_retrieval() -> dict:
    """hit@3 of search_manual on the retrieval gold set, by work package and by page."""
    hits = []
    for gold in read_jsonl(RETRIEVAL_GOLD):
        chunks = search_manual(gold["question"], k=RETRIEVAL_K)
        hits.append(
            {"id": gold["id"], **retrieval_hit(chunks, gold["expected_wp"], gold["expected_pages"])}
        )
    return {
        "wp": rate([h["wp"] for h in hits]),
        "page": rate([h["page"] for h in hits]),
        "questions": hits,
    }


def print_run(entry: dict) -> None:
    """One line per run: verdict, status, times, and its failed checks."""
    verdict = "PASS" if not entry["failures"] else "FAIL"
    causes = ", ".join(f"{h['step']} {h['cause']}" for h in entry["hypotheses"][:3]) or "-"
    print(
        f"{entry['label']:<8} {verdict} {entry['status']:<9} {entry['elapsed_s']:6.1f} s "
        f"llm={entry['llm_calls']:<2} hypotheses: {causes}"
    )
    for failure in entry["failures"]:
        print(f"         ! {failure}")


def print_rate(label: str, metric: dict) -> None:
    """One metric line, skipped when it applies to no run."""
    if metric["n"]:
        print(f"  {label:<64} {metric['rate']:.0%} ({metric['passed']}/{metric['n']})")


def print_summary(model: str, summary: dict, matching: dict, retrieval: dict) -> None:
    """Print the metrics of the run."""
    print(f"\n=== {model}")
    for key, label in RATE_METRICS:
        print_rate(label, summary["rates"][key])
    stable = summary["stability"]
    print_rate(f"Scenarios passing in at least 1 of {stable['k']} runs", stable["pass_at_k"])
    print_rate(f"Scenarios passing in all {stable['k']} runs", stable["pass_all_k"])
    print(
        f"  Flaky: {stable['flaky'] or 'none'}; always failing: {stable['always_fail'] or 'none'}"
    )
    for key, label in MATCHING_METRICS:
        print_rate(label, matching[key])
    for kind in ("wp", "page"):
        print_rate(f"Retrieval hit@3 ({kind})", retrieval[kind])
    for route, values in summary["routes"].items():
        print(f"  {route:<10} {values}")


def main() -> None:
    """Run the selected scenarios on one model, score them and write the results."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", default=config.LLM_MODEL, help="Ollama chat model.")
    parser.add_argument("--tags", nargs="*", default=DEFAULT_TAGS, help="Scenario tags to run.")
    parser.add_argument("--ids", nargs="*", help="Keep these scenario ids, e.g. D1 E03.")
    parser.add_argument("--repeat", type=int, default=1, help="Runs of each scenario.")
    args = parser.parse_args()
    config.LLM_MODEL = args.model
    use_fresh_runtime(args.model)
    titles = symptom_titles()
    entries = []
    for scenario in load_scenarios(args.tags, args.ids):
        for repeat in range(1, args.repeat + 1):
            label = scenario["id"] if args.repeat == 1 else f"{scenario['id']}#{repeat}"
            run = {**run_scenario(scenario, label), "label": label}
            entry = record(scenario, repeat, run, titles)
            print_run(entry)
            entries.append(entry)
    summary = summarize(entries)
    matching = evaluate_symptom_matching()
    retrieval = evaluate_retrieval()
    print_summary(args.model, summary, matching, retrieval)
    results = {
        "model": args.model,
        "date": date.today().isoformat(),
        "as_of": config.AS_OF_DATE.isoformat(),
        "tags": args.tags,
        "repeat": args.repeat,
        "summary": summary,
        "matching": matching,
        "retrieval": retrieval,
        "runs": entries,
    }
    RESULTS_DIR.mkdir(exist_ok=True)
    path = RESULTS_DIR / f"{args.model.replace(':', '_')}.json"
    path.write_text(json.dumps(results, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"\nResults: {path}\nReport: {write_report()}")


if __name__ == "__main__":
    main()
