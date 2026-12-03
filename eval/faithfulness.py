"""Add RAGAS faithfulness to a model's evaluation results, with a local judge model.

Reads eval/results/<model>.json written by run_eval.py and scores every text the agent's
LLM wrote (question answers and work-order openings) against the tool results it rested
on: the share of its statements those results support. The judge runs through Ollama's
OpenAI-compatible endpoint with its built-in reasoning off. Run it after run_eval.py, in
its own process (one model loaded at a time).
"""

import argparse
import json

from instructor.core import IncompleteOutputException
from openai import OpenAI
from ragas.llms import llm_factory
from ragas.metrics.collections import Faithfulness
from report import RESULTS_DIR, write_report

from industrial_maintenance_assistant import config

DEFAULT_JUDGE = "qwen3.8:27b"
# Ollama ignores the key, but the OpenAI client requires one.
OLLAMA_API_KEY = "ollama"
# The judge lists every statement of an answer as JSON: a work-order opening needs more than
# the agent's own cap (config.LLM_MAX_TOKENS); the cap still ends a runaway output.
JUDGE_MAX_TOKENS = 4096


def judge(model: str) -> Faithfulness:
    """The RAGAS faithfulness metric with a local judge, deterministic and reasoning off."""
    client = OpenAI(base_url=f"{config.OLLAMA_BASE_URL}/v1", api_key=OLLAMA_API_KEY)
    llm = llm_factory(
        model,
        provider="openai",
        client=client,
        max_tokens=JUDGE_MAX_TOKENS,
        temperature=0,
        reasoning_effort="none",
    )
    return Faithfulness(llm=llm)


def score_runs(runs: list[dict], metric: Faithfulness) -> list[dict]:
    """Faithfulness of each run that has an LLM-written answer and tool results."""
    scored = []
    for run in runs:
        if not run["answer"] or not run["contexts"]:
            continue
        try:
            result = metric.score(
                user_input=run["question"],
                response=run["answer"],
                retrieved_contexts=run["contexts"],
            )
        except IncompleteOutputException:
            # Reported as not judged rather than guessed: the mean leaves it out.
            scored.append({"label": run["label"], "score": None, "error": "judge output cut"})
            print(f"{run['label']:<8} not judged (judge output cut)")
            continue
        scored.append({"label": run["label"], "score": round(float(result.value), 3)})
        print(f"{run['label']:<8} {scored[-1]['score']:.2f}")
    return scored


def main() -> None:
    """Score the answers of one model's results file and update it and the report."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", required=True, help="Model whose results to score.")
    parser.add_argument("--judge", default=DEFAULT_JUDGE, help="Ollama model used as judge.")
    args = parser.parse_args()
    path = RESULTS_DIR / f"{args.model.replace(':', '_')}.json"
    results = json.loads(path.read_text(encoding="utf-8"))
    scored = score_runs(results["runs"], judge(args.judge))
    judged = [s["score"] for s in scored if s["score"] is not None]
    mean = round(sum(judged) / len(judged), 3) if judged else None
    results["faithfulness"] = {
        "judge": args.judge,
        "n": len(judged),
        "not_judged": len(scored) - len(judged),
        "mean": mean,
        "scores": scored,
    }
    path.write_text(json.dumps(results, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"\nMean faithfulness {mean} over {len(judged)} answers. Report: {write_report()}")


if __name__ == "__main__":
    main()
