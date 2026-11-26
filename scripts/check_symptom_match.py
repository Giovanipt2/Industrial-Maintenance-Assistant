"""Measure match_symptom on the calibration sentences and sweep the similarity threshold.

Reads data/eval/symptom_match_calibration.jsonl (technician sentences, in the manual
or not) and prints top-1/top-3 accuracy, the misses and a threshold table. Needs Ollama.
"""

import argparse
import json

from industrial_maintenance_assistant import config
from industrial_maintenance_assistant.data_tools.tools import rank_symptoms

CALIBRATION_JSONL = config.EVAL_DATA_DIR / "symptom_match_calibration.jsonl"
SWEEP_START, SWEEP_STOP, SWEEP_STEP = 0.48, 0.66, 0.01


def load_sentences() -> list[dict]:
    """Read the calibration sentences (id, text, expected_symptom_id, verified)."""
    with CALIBRATION_JSONL.open(encoding="utf-8") as file:
        return [json.loads(line) for line in file if line.strip()]


def evaluate(sentences: list[dict]) -> tuple[list[dict], list[dict]]:
    """Rank the malfunctions for each sentence; split in-manual and out-of-manual results."""
    inside, outside = [], []
    for sentence in sentences:
        ranked = rank_symptoms(sentence["text"])
        ids = [candidate["symptom_id"] for candidate in ranked]
        result = {**sentence, "best": ranked[0], "top3": ranked[:3]}
        if sentence["expected_symptom_id"] is None:
            outside.append(result)
        else:
            inside.append({**result, "rank": ids.index(sentence["expected_symptom_id"]) + 1})
    return inside, outside


def print_report(inside: list[dict], outside: list[dict]) -> None:
    """Print accuracy, misses, out-of-manual scores and the threshold sweep."""
    top1 = sum(r["rank"] == 1 for r in inside)
    top3 = sum(r["rank"] <= 3 for r in inside)
    verified = sum(r["verified"] for r in inside + outside)
    print(f"Sentences: {len(inside)} in the manual, {len(outside)} out; verified: {verified}")
    print(f"Top-1: {top1}/{len(inside)}   Top-3: {top3}/{len(inside)}")
    print("\nIn-manual misses (expected -> best, rank of expected):")
    for r in inside:
        if r["rank"] != 1:
            best = r["best"]
            print(
                f"  {r['id']} {r['expected_symptom_id']:>2} -> {best['symptom_id']:>2} "
                f"({best['similarity']:.3f}), rank {r['rank']} | {r['text']}"
            )
    print("\nOut-of-manual sentences (best match):")
    for r in outside:
        best = r["best"]
        print(f"  {r['id']} {best['symptom_id']:>2} ({best['similarity']:.3f}) | {r['text']}")
    print(f"\nThreshold sweep (current: {config.SYMPTOM_MATCH_THRESHOLD}):")
    print("  thr  | right top-1 kept | wrong top-1 kept | out accepted")
    right = [r["best"]["similarity"] for r in inside if r["rank"] == 1]
    wrong = [r["best"]["similarity"] for r in inside if r["rank"] != 1]
    out = [r["best"]["similarity"] for r in outside]
    steps = round((SWEEP_STOP - SWEEP_START) / SWEEP_STEP)
    for i in range(steps + 1):
        thr = round(SWEEP_START + i * SWEEP_STEP, 2)
        kept_right = sum(s >= thr for s in right)
        kept_wrong = sum(s >= thr for s in wrong)
        accepted = sum(s >= thr for s in out)
        print(
            f"  {thr:.2f} | {kept_right:>2}/{len(right)} | {kept_wrong}/{len(wrong)} | "
            f"{accepted}/{len(out)}"
        )


def main() -> None:
    """Run the calibration report."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args()
    inside, outside = evaluate(load_sentences())
    print_report(inside, outside)


if __name__ == "__main__":
    main()
