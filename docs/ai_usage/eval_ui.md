# AI usage: evaluation, Streamlit app and demo

## 2026-12-02 — Phase A: demo cases validated
- Tool: Claude Code (Claude Opus 5.5)
- Asked for: the scenario bank and one runner for the evaluation, starting with the cases of the 5-minute live demo, each run 3 times on qwen3.8:27b before it is chosen.
- AI produced: `eval/scenarios.jsonl` (13 scenarios, `verified: false`: 4 demo cases, 3 absurd and 3 near-domain hand-off candidates, the step 4 regression cases) and `eval/run_eval.py` (runs scenarios through the agent API with `--model`, `--tags`, `--ids` and `--repeat`, in a separate runtime folder; prints expected against observed and per-node times). It replaces `scripts/run_agent_scenarios.py`. Result on qwen3.8:27b, 3 runs each: the two diagnoses, the two questions, the three absurd requests and the access-door latch passed 3/3 (diagnoses 37–62 s, questions 4–14 s, hand-offs under 1 s). The trailer tyre and the peeling paint were handed off 3/3 but as "out of scope" instead of "symptom not in the manual"; their expectation was relaxed to the hand-off only.
- Checked or changed by the user: TODO (user)

## 2026-12-02 — Phase B: Streamlit app with a live view of the agent
- Tool: Claude Code (Claude Opus 5.5)
- Asked for: a lean Streamlit app for the 5-minute live demo that does not look like a black box: one line per node while the agent runs, the plan before and after the supervisor's rejection, and the agent graph with the visited nodes coloured.
- AI produced: `app/run_view.py` (pure functions over the API's stream events: one sentence per node, the node that runs next, the plan and hypothesis tables, the Graphviz source of the graph drawn from the compiled graph's own edges) and `app/streamlit_app.py` (demo cases as sidebar buttons, chat input, live timeline in a status box, graph, approval panel with approve / reject with comment / cancel, before-and-after plans, result with the work-order file and the run's metrics; it imports only `agent/api.py`). The scripted-LLM fixtures moved to `tests/conftest.py` so the app tests share them; `pythonpath = ["app"]` added to the pytest settings. Tests: 4 run-view tests and 1 AppTest run of the demo diagnosis (reject, then approve), without Ollama. Checked with the real qwen3.8:27b through AppTest on the 6 demo cases in demo order: no exception, GEN-03 paused in 55 s, revised in 5 s and approved in 8 s (WO-0130); GEN-05 39 s + 6 s (WO-0131); questions 8 s and 14 s; hand-offs under 1 s.
- Checked or changed by the user: TODO (user)
