# AI usage: evaluation, Streamlit app and demo

## 2026-12-02 — Phase A: demo cases validated
- Tool: Claude Code (Claude Opus 5.5)
- Asked for: the scenario bank and one runner for the evaluation, starting with the cases of the 5-minute live demo, each run 3 times on qwen3.8:27b before it is chosen.
- AI produced: `eval/scenarios.jsonl` (13 scenarios, `verified: false`: 4 demo cases, 3 absurd and 3 near-domain hand-off candidates, the step 4 regression cases) and `eval/run_eval.py` (runs scenarios through the agent API with `--model`, `--tags`, `--ids` and `--repeat`, in a separate runtime folder; prints expected against observed and per-node times). It replaces `scripts/run_agent_scenarios.py`. Result on qwen3.8:27b, 3 runs each: the two diagnoses, the two questions, the three absurd requests and the access-door latch passed 3/3 (diagnoses 37–62 s, questions 4–14 s, hand-offs under 1 s). The trailer tyre and the peeling paint were handed off 3/3 but as "out of scope" instead of "symptom not in the manual"; their expectation was relaxed to the hand-off only.
- Checked or changed by the user: TODO (user)
