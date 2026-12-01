# AI usage — Agent review

Log of the AI assistance used to review and finish the agent (`src/industrial_maintenance_assistant/agent/`) after it was merged on 28–29 Nov. One entry per step of the review plan. Person 4 consolidates these entries into `AI_USAGE.md`.

## 2026-12-01 — Review and plan
- Tool: Claude Code (Claude Opus 5.5)
- Asked for: a review of the merged agent against Project_Definition §5–§7 and §12, and a detailed plan to fix it.
- AI produced: a code review and a real run of the demo scenario (qwen3.8:27b), which showed that the final node crashed with this model, `get_result` always failed, the work order was inserted into the read-only incident log with a broken query and the error hidden, the supervisor's rejection comment was ignored, the diagnosis ranked "top up the coolant" above the open fan-belt finding, and questions (history, manual) had no route. A 5-step plan (data-layer additions, infrastructure, nodes, end-to-end runs, documentation).
- Decided by the user: work orders as Markdown + a runtime table; planner built in code and ordered by the LLM; one LLM call in intake; safety warnings from the manual; a question route; metrics in `get_result`; priority rule "high if open incident or MTBF < 30 days"; `level` in fault steps; the model's built-in reasoning always off.
- Checked or changed by the user: TODO (user)

## 2026-12-01 — Step 2: agent infrastructure
- Tool: Claude Code (Claude Opus 5.5)
- Asked for: the infrastructure of the plan: state, tools, work orders, graph routing, public API, with tests.
- AI produced: `state.py` (new fields intent, priority, estimated MTTR; reducers for evidence, tool_log, llm_calls, elapsed_s; the agent's MTTR was silently dropped before because the field was not declared), `tools.py` (the four contract functions wrapped with `tool()` so the LLM reads their own docstrings; `compact_result` trims long lists by item and keeps valid JSON instead of cutting at 3,000 characters), `work_orders.py` (priority rule, numbering after the highest WO id, Markdown document, row in `data/runtime/work_orders.db`; the incident log stays read-only), `graph.py` (routers moved here; question → respond, edit → executor, edited plan with errors → supervisor, rejected twice → handoff; `_timed` adds each node's run time), `api.py` (`get_result` fixed and extended with tool_calls, llm_calls, elapsed_s, priority; one `_stream` for start and resume; LangSmith metadata), minimal adaptations in `nodes.py`; 31 tests in `tests/agent/`. A real run checked the tool log, the evidence reducer, the timing and the work-order file and row.
- Checked or changed by the user: TODO (user)

## 2026-12-01 — Step 3: nodes and prompts
- Tool: Claude Code (Claude Opus 5.5)
- Asked for: the rewrite of the 10 nodes and their prompts following the plan, with tests that need no Ollama.
- AI produced: `prompts.py` (English prompts for intake, diagnosis, hypotheses, question answering, planner, final answer), `evidence.py` (evidence records per tool result; history signals computed in code: an open incident whose cause is a step of the symptom, and the same action repeated for the symptom; distinct sources), `nodes.py` rewritten (one structured intake call checked against the top-3 candidates and the asset list; ReAct diagnosis that counts tool calls and turns its conclusion into at most 3 hypotheses whose cause and level come from the fault table; planner whose steps are built in code and only ordered and annotated by the LLM; executor one step at a time with stock, who does it, manual warnings, MTTR and priority; validation of pages, parts and warnings; approval with approve/edit/reject/cancel; templates for hand-offs, cancellations and questions; one retry of an invalid structured answer). Tests: a scripted fake LLM in `tests/agent/conftest.py`, 29 node and evidence tests, 4 full runs through the public API. A test caught that the diagnosis under-counted its LLM calls; fixed. One real run of the demo with qwen3.8:27b (reasoning off) reached the work order in 70 s and 8 LLM calls, with the open fan-belt incident ranked first.
- Checked or changed by the user: TODO (user)
