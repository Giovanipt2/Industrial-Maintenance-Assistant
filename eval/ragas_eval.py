"""Add the RAGAS metrics to the evaluation results, with a local judge model.

--model M scores the answers of eval/results/<M>.json (first run of each scenario):
faithfulness of every text the agent's LLM wrote against the tool results it rested on,
answer relevancy of question answers to the question, and answer correctness of manual
answers against their reference. --retrieval scores search_manual's top 3 on the retrieval
gold set (context precision and recall), independent of the chat model, in
eval/results/retrieval.json. The judge runs through Ollama's OpenAI-compatible endpoint
with reasoning off. Run it after run_eval.py, in its own process.
"""

import argparse
import json
from pathlib import Path

from instructor.core import IncompleteOutputException
from openai import AsyncOpenAI, OpenAI
from ragas.embeddings import BaseRagasEmbedding, embedding_factory
from ragas.llms import InstructorBaseRagasLLM, llm_factory
from ragas.metrics.collections import (
    AnswerCorrectness,
    AnswerRelevancy,
    BaseMetric,
    ContextPrecisionWithReference,
    ContextRecall,
    Faithfulness,
)
from report import RESULTS_DIR, RETRIEVAL_JSON, write_report
from run_eval import RETRIEVAL_GOLD, RETRIEVAL_K, read_jsonl

from industrial_maintenance_assistant import config
from industrial_maintenance_assistant.knowledge.search import search_manual

DEFAULT_JUDGE = "qwen3.8:27b"
# Ollama ignores the key, but the OpenAI client requires one.
OLLAMA_API_KEY = "ollama"
# The judge lists every statement of an answer as JSON: a work-order opening needs more than
# the agent's own cap (config.LLM_MAX_TOKENS); the cap still ends a runaway output.
JUDGE_MAX_TOKENS = 4096
# Answer relevancy asks the judge for questions the answer would fit; at temperature 0 the
# questions are the same each time, so one is enough (RAGAS default: 3).
RELEVANCY_QUESTIONS = 1


def judge_llm(model: str) -> InstructorBaseRagasLLM:
    """The judge model through Ollama, deterministic and with reasoning off."""
    client = OpenAI(base_url=f"{config.OLLAMA_BASE_URL}/v1", api_key=OLLAMA_API_KEY)
    return llm_factory(
        model,
        provider="openai",
        client=client,
        max_tokens=JUDGE_MAX_TOKENS,
        temperature=0,
        reasoning_effort="none",
    )


def judge_embeddings() -> BaseRagasEmbedding:
    """The project's embedding model through Ollama (RAGAS calls it asynchronously)."""
    client = AsyncOpenAI(base_url=f"{config.OLLAMA_BASE_URL}/v1", api_key=OLLAMA_API_KEY)
    return embedding_factory("openai", config.EMBED_MODEL, client=client)


def judged(metric: BaseMetric, label: str, **inputs: object) -> dict:
    """Score one item; a judge output cut at the token cap is "not judged", never guessed."""
    try:
        score = round(float(metric.score(**inputs).value), 3)
    except IncompleteOutputException:
        print(f"  {metric.name:<34} {label:<8} not judged (judge output cut)")
        return {"label": label, "score": None, "error": "judge output cut"}
    print(f"  {metric.name:<34} {label:<8} {score:.2f}")
    return {"label": label, "score": score}


def summary(scored: list[dict]) -> dict:
    """Mean of the judged items, with how many were judged and how many were not."""
    values = [s["score"] for s in scored if s["score"] is not None]
    return {
        "n": len(values),
        "not_judged": len(scored) - len(values),
        "mean": round(sum(values) / len(values), 3) if values else None,
        "scores": scored,
    }


def score_answers(
    runs: list[dict], llm: InstructorBaseRagasLLM, embeddings: BaseRagasEmbedding
) -> dict:
    """Faithfulness, answer relevancy and answer correctness of the first run of each scenario.

    Args:
        runs: The runs of a results file written by run_eval.py.
        llm: The judge model.
        embeddings: The embedding model used by relevancy and correctness.

    Returns:
        {metric: summary()} for faithfulness, answer_relevancy and answer_correctness.
    """
    metrics = {
        "faithfulness": Faithfulness(llm=llm),
        "answer_relevancy": AnswerRelevancy(
            llm=llm, embeddings=embeddings, strictness=RELEVANCY_QUESTIONS
        ),
        "answer_correctness": AnswerCorrectness(llm=llm, embeddings=embeddings),
    }
    scored: dict[str, list[dict]] = {name: [] for name in metrics}
    for run in runs:
        if run["repeat"] != 1 or not run["answer"]:
            continue
        question, answer, label = run["question"], run["answer"], run["label"]
        if run["contexts"]:
            scored["faithfulness"].append(
                judged(
                    metrics["faithfulness"],
                    label,
                    user_input=question,
                    response=answer,
                    retrieved_contexts=run["contexts"],
                )
            )
        if run["route"] == "question":
            scored["answer_relevancy"].append(
                judged(metrics["answer_relevancy"], label, user_input=question, response=answer)
            )
        if run["reference"]:
            scored["answer_correctness"].append(
                judged(
                    metrics["answer_correctness"],
                    label,
                    user_input=question,
                    response=answer,
                    reference=run["reference"],
                )
            )
    return {name: summary(items) for name, items in scored.items()}


def score_retrieval(llm: InstructorBaseRagasLLM) -> dict:
    """Context precision and recall of search_manual's top 3 on the retrieval gold set.

    Returns:
        {k, context_precision: summary(), context_recall: summary()}.
    """
    precision = ContextPrecisionWithReference(llm=llm)
    recall = ContextRecall(llm=llm)
    scored: dict[str, list[dict]] = {"context_precision": [], "context_recall": []}
    for gold in read_jsonl(RETRIEVAL_GOLD):
        chunks = search_manual(gold["question"], k=RETRIEVAL_K)
        contexts = [f"WP {c['wp']} p. {c['page']}: {c['text']}" for c in chunks]
        inputs = {
            "user_input": gold["question"],
            "reference": gold["reference_answer"],
            "retrieved_contexts": contexts,
        }
        scored["context_precision"].append(judged(precision, gold["id"], **inputs))
        scored["context_recall"].append(judged(recall, gold["id"], **inputs))
    return {"k": RETRIEVAL_K, **{name: summary(items) for name, items in scored.items()}}


def write_json(path: Path, data: dict) -> None:
    """Write a results file as indented UTF-8 JSON."""
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def main() -> None:
    """Score one model's answers and/or the retriever, then update the report."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", help="Model whose results to score.")
    parser.add_argument("--retrieval", action="store_true", help="Score the retriever.")
    parser.add_argument("--judge", default=DEFAULT_JUDGE, help="Ollama model used as judge.")
    args = parser.parse_args()
    if not args.model and not args.retrieval:
        parser.error("give --model, --retrieval or both")
    llm = judge_llm(args.judge)
    if args.model:
        path = RESULTS_DIR / f"{args.model.replace(':', '_')}.json"
        results = json.loads(path.read_text(encoding="utf-8"))
        results["ragas"] = {"judge": args.judge} | score_answers(
            results["runs"], llm, judge_embeddings()
        )
        write_json(path, results)
    if args.retrieval:
        write_json(RETRIEVAL_JSON, {"judge": args.judge} | score_retrieval(llm))
    print(f"\nReport: {write_report()}")


if __name__ == "__main__":
    main()
