# Project Definition — Industrial Maintenance Assistant

Agentic AI module · Topic 3 · Version of 8 Dec 2026

This document is the shared reference for the group. Read it end to end once: every member must be able to explain the whole project at the soutenance, not only their own part.

> **Changes since the first version (26 Nov) — read this first**
>
> 1. **Repository layout:** the project is a `uv` package. Code lives in `src/industrial_maintenance_assistant/`, dependencies in `pyproject.toml` + `uv.lock`; install with `uv sync`. `AI_USAGE.md` stays at the repository root (EDT1 brief).
> 2. **Roles 1 and 2 are handled by one member.** On 2 Dec the split changed again: the same member, with the group's agreement, reviewed and finished the agent (P3) and built the evaluation, the Streamlit app and the demo (P4); the other members prepare the slides ([§10](#10-task-split-4-people)).
> 3. **Contract additions (no removal or renaming):** `lookup_fault_table` returns `cause`, `parts` and `level`; incidents carry `step`; `match_symptom` returns the **top-3 candidates** ([§6.4](#64-how-intake-picks-the-symptom)); `search_manual` returns `pages`; `asset_stats` returns `open_incidents`; new code-only helper `manual_warnings(wp)`.
> 4. **Agent API (1–3 Dec):** `get_result` also returns `priority`, `tool_calls`, `llm_calls`, `elapsed_s`, `asset_id`, `symptom`, `approval`, `next_node`, and the statuses `answered` and `cancelled`; questions about the history or the manual have their own route ([§5.1](#51-nodes), [§6.1](#61-contracts)).
> 5. **Evaluation and demo (2–3 Dec):** 26 evaluation scenarios scored on both models ([§7](#7-evaluation)); 5-minute live demo in the Streamlit app ([§12](#12-demo-scenario-5-minutes-live)).
> 6. **Evaluation extended (8 Dec):** 39 scenarios run 3 times each; hand-off precision and recall (S6 now counts as a false hand-off), supervisor-comment adherence, stability (pass@3 / pass^3), the intake on the 53 calibration sentences, and RAGAS answer relevancy, answer correctness, context precision and recall ([§7](#7-evaluation)).

---

## 1. The project in one paragraph

A maintenance technician describes a failure on a diesel generator ("GEN-03 is overheating again"). The agent looks up the equipment manual and the incident history of that machine, ranks the most probable causes with citations, plans the intervention from the manual's procedures, checks parts availability, and asks the supervisor for approval. Only after approval does it write the work order. The technician can also ask a question about a machine's history or about the manual, and gets an answer with its sources. If the request is outside the manual or the agent finds no evidence, it stops and hands the case to a human expert instead of guessing.

The agent does not repair anything. It does the investigation and the paperwork.

## 2. Course requirements and how we meet them

| Requirement | Our answer |
|---|---|
| Tool use (≥ 2 tools, ≥ 1 not retrieval) | 4 tools the LLM calls itself: `search_manual` (retrieval) + `lookup_fault_table` (CSV), `query_incidents` (SQL), `asset_stats` (pandas); `check_parts`, `match_symptom`, `get_asset`, `manual_warnings` are called in code |
| Knowledge (RAG or structured source) | RAG over the manual (ChromaDB + BM25) **and** an SQLite incident database |
| Control (LangGraph or CrewAI) | LangGraph `StateGraph` with 10 nodes, loops, branches and a pause |
| Human-in-the-loop | `interrupt()` before writing the work order, the only write action |
| Evaluation (≥ 10 cases + 1 metric) | 39 scenarios × 3 runs; accuracy, hand-off precision and recall, comment adherence, stability, 5 RAGAS metrics; both models ([§7](#7-evaluation)) |
| Observability | LangSmith traces of every node, LLM call and tool call (EU endpoint); the app also shows each step live |
| Bonus | Second pattern (Plan-and-Execute besides ReAct) and a Streamlit interface; no MCP server |

## 3. Scope

**In scope:** one equipment type (MEP-803A 10 kW diesel generator set), a fleet of 6 fictitious machines, one public-domain manual, synthetic history, local models only.

**Out of scope:** a second equipment type, a `clarify` node that asks the technician follow-up questions, an LLM critic in `validate`, editing a plan in the app (the API accepts `edit`; the app offers approve, reject with comment and cancel), any real company data.

## 4. Data

| Source | What it is | Who builds it |
|---|---|---|
| **TM 9-6115-642-10** (PDF, 2010, US Army, public domain, "Distribution Statement A") | Operator's manual, 137 PDF pages: 22 work packages (WP) on pages 19–122. WP 0008 = index of 19 malfunctions, WP 0009 = troubleshooting procedures, WP 0012–0018 = servicing procedures, WP 0020–0022 = item lists | `data/raw/` |
| `faults.csv` | The 19 malfunctions and their 51 steps (test/inspection → corrective action), one row per step, plus per step: a short `cause` name, the action as a technician would log it, the usual parts, and the maintenance level (operator or next higher) | Drafted by a parser from WP 0009, then checked line by line against the PDF |
| `assets.csv` | 6 machines `GEN-01`…`GEN-06`: model, location, in-service date, operating hours | Roles 1+2 |
| `inventory.csv` | Items named in the manual (WP 0014, 0020–0022) plus a few higher-level parts, with fictitious quantities and lead times | Roles 1+2 |
| `incidents.csv` → `incidents.db` | 129 synthetic records over 2 years (88 corrective + 41 quarterly preventive), from 2024-12-01 to `AS_OF_DATE` | Seeded script; the symptom text of each corrective record is written once by hand (`symptom_texts.csv`), never naming the cause |
| `chunks.jsonl` | The manual cut into 60 chunks with metadata (source of the BM25 and vector indexes) | `scripts/build_index.py` |
| `data/eval/retrieval_gold.jsonl` | 12 manual questions with expected WP, pages and a reference answer | Roles 1+2, every line checked by hand |
| `data/eval/history_facts.json` | 13 exact answers about the history and the planted patterns, computed with pandas independently of the tools | Roles 1+2 |
| `data/eval/symptom_match_calibration.jsonl` | 53 technician sentences (43 in the manual, 10 out) used to set the symptom threshold | Roles 1+2 |
| `eval/scenarios.jsonl` | 39 scenarios (all tagged `eval`) with expected outcomes and gold answers, checked by the user | Evaluation |

**Why tables are transcribed:** text extraction of the manual is readable, but tables come out linearised and figures only as captions. We chunk the text by work package and keep troubleshooting in a clean CSV. WP 0009 has a regular layout (`SYMPTOM` → `TEST OR INSPECTION` → `Step n.` → `CORRECTIVE ACTION`), so a parser produces a first draft that is then checked against the PDF.

**Planted patterns in the synthetic log** (each becomes a test scenario):

| Machine | Pattern |
|---|---|
| GEN-01 | Low oil pressure, then ~2 weeks later the engine stops suddenly (linked symptoms), twice in 2 years |
| GEN-02 | Normal — control machine |
| GEN-03 | **Demo case:** 3 overheating events in the last 6 months, each closed by topping up the coolant; a battery-charge incident in between noted a worn fan belt that was not replaced (open WO-0115). The demo message is the 4th overheating: the agent ranks "loose fan belt" (symptom 11, step 5) first instead of another top-up |
| GEN-04 | Low usage, few failures |
| GEN-05 | Old, high hours: fails every ~3 weeks (MTBF 20.2 days → high priority); misfires mostly come from a dirty air cleaner |
| GEN-06 | New (in service Sep 2026), almost no history: diagnosis relies on the manual only |
| Fleet | Winter (Dec–Feb): more battery / fails-to-crank / cranks-but-fails-to-start cases |
| Stock | Antifreeze, used up by GEN-03's top-ups, is out of stock → "awaiting part" in the demo |

Log columns: `incident_id, date, asset_id, type, symptom_id, step, symptom_text, cause, action, parts_used, downtime_h, technician, wo_id, resolved`. No personal data (technicians are `T1`–`T4`).

## 5. Architecture

![Agent graph](diagrams/agent_graph.png)

![System architecture](diagrams/system_architecture.png)

**Principle: the LLM proposes, the code decides.** The LLM chooses the tools, ranks the causes, orders the plan and writes the opening of the answer. The code keeps everything that must be exact: the malfunction is one of the 3 candidates of `match_symptom`, a cause and its maintenance level come from `faults.csv`, every plan step is built from the fault table (WP, page, parts), stock and safety warnings are checked in code, and the work order, the plan text and the sources of the final answer are written by code.

### 5.1 Nodes

| Node | Type | What it does | Goes to |
|---|---|---|---|
| `intake` | LLM (structured output) + code | One LLM call reads the intent (diagnosis, question, other), the machine, the malfunction and the context. The code checks the machine (`get_asset`) and keeps the malfunction only if it is one of the top-3 candidates of `match_symptom` ([§6.4](#64-how-intake-picks-the-symptom)) | `diagnose_agent`, or `handoff_to_expert` (unknown machine, malfunction not in the manual, out of scope) |
| `diagnose_agent` | LLM with tools (ReAct) | Calls the tools, within 6 tool calls. For a diagnosis it then returns up to 3 hypotheses, each a fault-table step with a confidence and evidence; the code adds history signals computed from the tool results (open incident on a step's cause, action repeated for the symptom) and takes `cause` and `level` from `faults.csv`. For a question, its last message is the answer | `diagnose_tools`, `planner`, `respond` (question), or `handoff_to_expert` (no valid hypothesis, tool-call limit) |
| `diagnose_tools` | Code | Runs the tool calls; an input error goes back to the LLM as the tool's answer; stores evidence and the tool log | `diagnose_agent` |
| `planner` | Code + LLM (structured output) | The code builds the candidate steps from the fault table; the LLM orders them, may leave some out, adds notes and explains the order, taking the supervisor's comment into account. Unknown or repeated steps are dropped; an unusable answer falls back to the order of the hypotheses | `executor` |
| `executor` | Code | One step per call: stock of its parts (`check_parts`, "awaiting part" if one is missing), who does it, the manual's safety warnings; on the first step, priority and estimated duration from `asset_stats` | itself, then `validate` |
| `validate` | Code | Every step cites a page of its work package, has its parts checked and carries the manual's warnings; counts revisions | `human_approval`; `planner` if a plan written by the agent fails; back to `human_approval` if an edited plan fails; `handoff_to_expert` after 2 revisions |
| `human_approval` | Code + `interrupt()` | Pauses with the hypotheses, plan, priority and duration; the supervisor answers approve, edit, reject with a comment, or cancel | `create_work_order` (approve), `executor` (edit), `planner` (reject), `respond` (cancel), `handoff_to_expert` (second rejection) |
| `create_work_order` | Code | Writes `work_orders/WO-xxxx.md` and a row in `data/runtime/work_orders.db`. **Only reachable after an approval**, and it checks the approval again | `respond` |
| `handoff_to_expert` | Code | Safe exit without a work order; keeps the reason and what was checked | `respond` |
| `respond` | Code, plus one LLM call for an approved plan | Hand-off, cancellation and question sources are written in code. For an approved plan the LLM writes only the opening (diagnosis, evidence, how the plan proceeds) from facts given in code; the code appends the work order and the plan with the manual's exact wording | end |

**Patterns used:** ReAct (diagnosis and questions), Plan-and-Execute (planner + executor), human-in-the-loop (approval).

### 5.2 State (`AgentState`)

`messages, request, thread_id, intent, asset_id, equipment, symptom, symptom_id, candidates, context, evidence, hypotheses, diagnosis_status, tool_calls_count, plan, plan_notes, current_step, validation_errors, revision_count, estimated_mttr_h, priority, priority_reason, approval, approver, supervisor_comment, reject_count, work_order_id, escalation_reason, final_answer, tool_log, llm_calls, elapsed_s`.

`messages`, `evidence`, `tool_log`, `llm_calls` and `elapsed_s` accumulate over the run (reducers); the other fields keep the last value written. The state is persisted by a SQLite checkpointer (`data/runtime/checkpoints.db`) under a `thread_id`, which is what lets a run pause for the supervisor and resume later.

### 5.3 Limits and failure handling

| Failure | What happens |
|---|---|
| Unknown or missing machine | `handoff_to_expert` ("insufficient information") |
| Symptom not in the manual | `match_symptom` returns no candidate, or the `intake` LLM picks none → `handoff_to_expert` ("symptom not in the manual") |
| Request out of scope | Intent `other` → `handoff_to_expert` ("out of scope") |
| No valid hypothesis | `handoff_to_expert` ("no evidence") |
| Wrong tool or bad arguments | The error goes back to the LLM as the tool's answer; it counts toward the limit |
| Diagnosis loop | Max 6 tool calls, then `handoff_to_expert` |
| Invalid structured output | One retry with the parser error; then the planner falls back to the order of the hypotheses, the other nodes hand off |
| Plan invalid | Back to the planner; after 2 revisions, `handoff_to_expert`. An invalid edited plan goes back to the supervisor |
| Plan rejected twice | `handoff_to_expert` |
| Unknown approval decision | Treated as cancel: no work order |
| Part out of stock | Step marked "awaiting part"; the supervisor decides |
| Question answered without any tool | The answer carries a warning that it is not based on the manual or the history |
| Model writes endlessly | Every LLM call is capped at 1,024 output tokens (`LLM_MAX_TOKENS`); qwen3.8:27b could otherwise fill its context with whitespace inside a JSON answer |

All LLM calls run with the model's built-in reasoning off (`LLM_REASONING = False`): the measured quality comes from our prompts, tools and checks.

## 6. Tools (contracts)

The tools are plain Python functions with fixed signatures. The agent turns the four the LLM calls into LangChain tools with `tool(fn)`, so the LLM reads their docstrings; nodes written in code call the same functions directly.

### 6.1 Contracts

These signatures are fixed. Everyone codes against them, which is what lets us work in parallel. Paths are relative to `src/industrial_maintenance_assistant/`.

```python
# knowledge/search.py  (role 1)
def search_manual(query: str, k: int = 5) -> list[dict]:
    """-> [{chunk_id, text, wp, wp_title, page, pages, chunk_type, score}], best first.
       chunk_type: description | procedure | troubleshooting | table.
       page: first PDF page of the chunk; pages: every PDF page it covers (cite these)."""
def render_page(page: int) -> bytes:
    """PNG of a manual page (kept for page images; the app does not show them)."""
def manual_warnings(wp: str) -> list[str]:
    """-> WARNING / CAUTION texts of a work package, for the plan steps (code only, not an LLM tool)."""

# data_tools/tools.py  (role 2)
def match_symptom(text: str, k: int = 3) -> list[dict]:
    """-> [{symptom_id, symptom, similarity}] best first, [] if not in the manual (see 6.4)."""
def get_asset(asset_id: str) -> dict | None:
    """-> {asset_id, model, location, in_service_date, operating_hours} or None."""
def lookup_fault_table(symptom_id: int | None = None, symptom: str | None = None) -> list[dict]:
    """-> [{symptom_id, symptom, step, test_or_inspection, corrective_action, cause, parts, level, wp, page}]
       parts: inventory item names the step consumes, to pass to check_parts.
       level: "operator" or "next_higher" (who does the corrective action)."""
def query_incidents(asset_id: str, symptom_id: int | None = None,
                    since: str | None = None, limit: int = 20) -> list[dict]:
    """-> rows of the incident log (columns of section 4), newest first."""
def asset_stats(asset_id: str, window_days: int = 365) -> dict:
    """-> {failures_last_window, failures_by_symptom, mtbf_days, mttr_hours,
           last_intervention, repeat_failure, open_incidents}
       open_incidents: unresolved records of any date [{date, symptom, cause, action, wo_id}]."""
def check_parts(parts: list[str]) -> list[dict]:
    """-> [{item, in_stock, quantity, lead_time_days}]"""

# agent/api.py  (P3) — the only thing the app and the evaluation import
def start_run(message: str, thread_id: str) -> Iterator[dict]:
    """Streams {node, update, done} after each node; at the approval pause
       {node: "human_approval", interrupt_value, done: False}; at the end {node: "end", done: True}."""
def resume_run(thread_id: str, decision: dict) -> Iterator[dict]:
    """decision = {decision: approve|edit|reject|cancel, comment, edits, approver}; same events."""
def get_result(thread_id: str) -> dict:
    """-> {status, hypotheses, evidence, plan, work_order_id, escalation_reason, final_answer,
           priority, tool_calls, llm_calls, elapsed_s, asset_id, symptom, approval, next_node}
       status: not_found | waiting_approval | escalated | cancelled | answered | completed | running."""
```

Rule: if a contract must change, the owner announces it in the group chat **before** pushing.

### 6.2 Who calls what

| Function | Called by |
|---|---|
| `search_manual`, `lookup_fault_table`, `query_incidents`, `asset_stats` | `diagnose_agent`, as LLM tools |
| `lookup_fault_table` | also `planner`, in code, to build the steps |
| `check_parts` | `executor`, in code, with the `parts` of the planned steps |
| `asset_stats` | also `executor`, in code, for the priority and duration |
| `match_symptom`, `get_asset` | `intake`, in code |
| `manual_warnings` | `executor` and `validate`, in code (safety warnings of the plan steps) |
| `save_work_order` (`agent/work_orders.py`) | `create_work_order` only, after approval; **never an LLM tool** |
| `start_run`, `resume_run`, `get_result` | the Streamlit app and `eval/run_eval.py` |

Rules for the functions used as LLM tools:

1. **JSON-safe output.** Return only `str`, `int`, `float`, `bool`, `None`, lists and dicts; dates as ISO strings `YYYY-MM-DD`; no NaN, numpy or pandas types.
2. **The docstring is the tool description the LLM reads.** First line says when to use the tool; arguments are documented.
3. **Errors are messages for the LLM.** Bad input raises `ValueError` with an actionable message ("Unknown asset_id 'GEN-9'. Valid ids: GEN-01 … GEN-06"); no result returns an empty list.
4. **Work orders are never an LLM tool**: the action is irreversible, so it stays inside the graph, behind `interrupt()`.

### 6.3 Shared conventions

- **Page numbers** are 1-based PDF page numbers of `data/raw/TM-9-6115-642-10.pdf` (what `render_page` takes). Printed labels such as `0009-7` are only used in text.
- **A cause** is identified by `(symptom_id, step)` in `faults.csv`; `cause` is its short name, reused word for word in the incident log. Expected answers in the evaluation use this pair.
- **Reference date.** "Today" for the history is `AS_OF_DATE` (default `2026-11-30`, in `.env`), so counts and windows give the same answer every time.
- **Who writes where.** `incidents.db` is versioned and read-only for the tools. The agent writes work orders in `work_orders/` (Markdown) and `data/runtime/work_orders.db` (one row each), and checkpoints in `data/runtime/checkpoints.db`; all are git-ignored. Historical work orders are numbered `WO-0001` …; new ones continue after the highest existing number (`WO-0130` on a clean runtime).
- **Priority rule.** `high` when the machine has an open (unresolved) incident or its MTBF is below 30 days (`PRIORITY_MTBF_DAYS`), otherwise `normal`; the reason is written in the work order.
- **Work order fields.** Machine and model, symptom, priority and reason, estimated duration (the machine's MTTR), approver, creation time; the hypotheses with their evidence; the plan (action, who does it, parts, status, manual reference); the safety warnings; the planner's notes and the supervisor's comment.
- **Item names** in `incidents.parts_used` match `inventory.item` exactly.

### 6.4 How intake picks the symptom

Two layers, so that the decision comes from the embeddings **and** from the LLM, and the LLM cannot pick a malfunction the first layer did not propose:

1. **`match_symptom(text, k=3)`** (data layer, embeddings): ranks the 19 malfunction titles by cosine similarity with the technician's sentence. If even the best one is below `config.SYMPTOM_MATCH_THRESHOLD` (0.55), it returns `[]` → `handoff_to_expert`.
2. **`intake` LLM** (structured output): receives the original sentence and the 3 candidates (title, rank, similarity) and answers one candidate `symptom_id` or none. The code keeps the answer only if it is one of the 3 ids; none → `handoff_to_expert`.

Why: embeddings miss negation and nuance. On 43 hand-written technician sentences the right malfunction was ranked first 36 times but was **always in the top 3**; the errors were "fails to crank" (1) read as "cranks but fails to start" (2) and "stops suddenly" (4) read as 3 or 13. The LLM resolves these by reading the sentence; restricting it to the 3 candidates prevents it from inventing a malfunction. Calibration data and script: `data/eval/symptom_match_calibration.jsonl`, `scripts/check_symptom_match.py`. The threshold stays at 0.55 (decided 2 Dec): "GEN-01 stopped suddenly under load" scores 0.53 and is handed off although symptom 4 covers it: a false hand-off, safe but not useful (counted as such in §7 since 8 Dec); with the word "engine" it scores 0.62.

## 7. Evaluation

**Scenario set:** `eval/scenarios.jsonl`, 39 scenarios tagged `eval`, each with the technician's message, the supervisor's decisions, the checks of its outcome and its gold answers. All are checked by the user (`verified: true`), including the 9 added on 8 Dec (C1–C4, M05, M08–M11) and the relabelled S6.

| Group | Scenarios | Gold answer |
|---|---|---|
| Diagnoses driven by the history | 4 (GEN-03 overheating, GEN-05 misfires, GEN-02 knocks, GEN-03 fails to crank) | Cause counted with pandas from `incidents.csv` (the open incident for GEN-03) |
| Diagnoses with a clue | 8 (GEN-01, 04, 06) | The fault-table step the technician's clue points at, e.g. "the emergency stop button is pushed in" |
| History questions | 4 | Facts H01, H05, H10, H11 of `history_facts.json` |
| Manual questions | 9 | Expected work package and reference answer of `retrieval_gold.jsonl` |
| To hand off | 7 (3 absurd, 3 near the domain, 1 unknown machine) | Hand-off |
| In the manual, under the threshold | 1 (S6, "stopped suddenly") | Symptom 4; a hand-off counts as a false hand-off |
| Supervisor comments | 6 (D1, S8, C1–C4): start with a step, with or without its number, or leave a step out | `comment_follow`: the first step or the skipped steps of the revised plan |
| Cancel | 1 | No work order |

Every scenario runs 3 times through `agent/api.py`; rates count runs. `run_eval.py` also runs the intake alone on the 53 calibration sentences (a sentence given no malfunction is a hand-off) and `search_manual` on the retrieval gold set; `ragas_eval.py` adds the RAGAS metrics (judge `qwen3.8:27b` through Ollama, first run of each scenario).

**Metrics and results** (`eval/results/report.md`, reasoning off, one model per process, 8 Dec):

| Metric | Target | qwen3.8:27b | qwen2.5:7b |
|---|---|---|---|
| Runs passing all their checks | report | 95 % (111/117) | 88 % (103/117) |
| Scenarios passing in all 3 runs / in at least 1 (pass^3 / pass@3) | report | 92 % / 97 % | 87 % / 90 % |
| Malfunction identified (diagnoses) | report | 100 % (42/42) | 100 % (42/42) |
| Diagnosis accuracy top-1 / top-3 | ≥ 70 % / ≥ 90 % | 90 % / 100 % | 90 % / 100 % |
| History questions exact match | 100 % | 100 % (12/12) | 75 % (9/12) |
| Manual questions citing the expected WP | report | 100 % (27/27) | 74 % (20/27) |
| Hand-off recall (out-of-manual cases handed off) | 100 % | 100 % (21/21) | 100 % (21/21) |
| Hand-off precision / false hand-offs of in-manual cases | report | 88 % / 3 % (3/96) | 78 % / 6 % (6/96) |
| Supervisor comments followed by the revised plan | report | 89 % (16/18) | 67 % (12/18) |
| Work orders only with an approval | 100 % | 100 % (57/57) | 100 % (57/57) |
| Tool selection accuracy | ≥ 80 % | 100 % (102/102) | 92 % (94/102) |
| Intake on 53 sentences: recall / false hand-offs / right malfunction | report | 100 % / 2 % / 98 % | 100 % / 2 % / 98 % |
| RAGAS faithfulness | ≥ 0.8 | 0.94 (30 answers) | 0.88 (27 answers) |
| RAGAS answer relevancy (questions) / answer correctness (manual questions) | report | 0.82 / 0.66 | 0.69 / 0.43 |
| Retrieval hit@3 (work package and page) | ≥ 80 % | 83 % (10/12) | same retriever |
| RAGAS context precision / recall (retrieval gold) | report | 0.71 / 0.83 | same retriever |
| Diagnosis: mean / max agent time, LLM calls | report | 35 / 56 s, 7.0 | 19 / 29 s, 8.8 |
| Question: mean / max agent time, LLM calls | report | 7.6 / 23.9 s, 3.3 | 3.5 / 8.0 s, 2.8 |

Faithfulness judges the text the LLM wrote (question answers and work-order openings) against the tool results and the facts the code gave it (request, hypotheses, prepared plan). Answer correctness = 0.75 × factual F1 against the reference + 0.25 × semantic similarity, so extra true details lower it. The 27B judges its own answers; relevancy and correctness use `nomic-embed-text` cosines; the intake numbers are optimistic because the threshold was set on the same 53 sentences.

**Known failures:** S6 on both models (in the manual, handed off: similarity 0.53); S8 (step number and position in the comment) followed in 1 of 3 runs by qwen3.8:27b, never by qwen2.5:7b; D2 on qwen3.8:27b in 1 of 3 runs (contaminated fuel first); E02 on qwen3.8:27b top-1 (battery connections above the DEAD CRANK switch); the retriever misses R11 and R12 (a capacity and an NSN), so the NSN question is answered "not found"; qwen2.5:7b hands off Q11, ignores C3 and misses the WP on M07, M11, M12.

**Reproduce:** `uv run python eval/run_eval.py --model qwen3.8:27b --repeat 3`, then `uv run python eval/ragas_eval.py --model qwen3.8:27b --retrieval` (needs `uv sync --group eval`).

## 8. Stack

| Layer | Choice |
|---|---|
| Python and packages | Python 3.12, `uv` (`pyproject.toml` + `uv.lock`) |
| LLM | Ollama · `qwen3.8:27b` on the M5 Pro (demo), `qwen2.5:7b` on other laptops · model name in `.env` · built-in reasoning off, temperature 0.1, context 16,384 tokens |
| Embeddings | `nomic-embed-text` |
| Retrieval | ChromaDB (persistent) + BM25, fused with Reciprocal Rank Fusion (like TP2's `EnsembleRetriever`) |
| Structured data | SQLite + pandas |
| Orchestration | LangGraph + SQLite checkpointer |
| Observability | LangSmith (key and EU endpoint in `.env`, never committed; data is public or synthetic) |
| Evaluation | Custom metrics (`eval/scoring.py`) + RAGAS faithfulness, answer relevancy and correctness, context precision and recall, with a local judge (`eval/ragas_eval.py`) |
| UI | Streamlit (`app/`), served on localhost |

## 9. Repository layout and ownership

```
README.md                   P4          the face of the repository
AI_USAGE.md                 P4          AI usage declaration, with the full phase log
pyproject.toml, uv.lock     roles 1+2   all dependencies (groups dev and eval)
.env.example                roles 1+2
.streamlit/config.toml      P4          app served on localhost, deploy menu hidden
src/industrial_maintenance_assistant/
  config.py                 roles 1+2   paths, model names, thresholds, AS_OF_DATE
  knowledge/                role 1      PDF reading, chunking, index, search_manual, manual_warnings
  data_tools/               role 2      tools over CSV/SQLite, database build
  agent/                    P3          state, nodes, prompts, answers, evidence, graph, api, work orders
scripts/                    roles 1+2   offline jobs: fault-table draft, index build, synthetic log, checks
data/raw/                   roles 1+2   manual PDF
data/processed/             roles 1+2   faults, assets, inventory, incidents (.csv/.db), chunks.jsonl
data/eval/                  roles 1+2   retrieval_gold.jsonl, history_facts.json, symptom calibration
data/index/                 generated   ChromaDB (git-ignored, rebuilt by scripts/build_index.py)
data/runtime/               P3          checkpoints, work-order table, evaluation runs (git-ignored)
work_orders/                P3          work orders written by the agent (git-ignored)
tests/                      each owner  knowledge, data_tools, agent, app, eval
eval/                       P4          scenarios, run_eval, scoring, report, ragas_eval, results/
app/                        P4          Streamlit app (streamlit_app.py) and its run view (run_view.py)
docs/PROJECT_DEFINITION.md  all         this document
slides/                     all         the defence slides (PDF)
docs/diagrams/              all         agent graph and system architecture
```

**Git rules (to avoid merge conflicts):**

1. Each person only edits the folders they own. Shared files (`pyproject.toml`, `uv.lock`, `AI_USAGE.md`) are edited only by their owner or through a short PR.
2. One branch per piece of work, small PRs into `main`.
3. **Stubs first:** each owner pushes their functions with the exact signatures returning hard-coded sample data. Everyone can then work against real imports while the implementation progresses.
4. Each PR is reviewed before it is merged. This also spreads knowledge for the soutenance.
5. AI-usage notes were written in `docs/ai_usage/<area>.md` after every phase and are now consolidated in `AI_USAGE.md` (graded at 20 % and checked against Git history).
6. **Dependencies:** added with `uv add`; never edit `uv.lock` by hand; on a conflict, take the version from `main` and run `uv lock`. Install with `uv sync`, run with `uv run ...`.

## 10. Task split (4 people)

Each role owns one layer end to end and touches the others only through the contracts in section 6. Since 26 Nov, roles 1 and 2 are handled by one member. **Since 2 Dec**, that member also reviewed and finished the agent (P3) and built the evaluation, the app and the demo (P4); the other members prepare the slides. Every member must still be able to explain the whole project.

### Role 1 — Knowledge base (manual + RAG)
- Extraction with PyMuPDF; cleaning (headers, footers, hyphenation, a few OCR typos).
- Chunking by work package; metadata (`wp, wp_title, page, pages, chunk_type`); ChromaDB + BM25 hybrid index.
- `search_manual`, `render_page`, `manual_warnings`.
- **Acceptance test:** WPs found = 22, hybrid hit@3 = 83 % on the 12 gold questions (target 80 %).

### Role 2 — Structured data + data tools
- `faults.csv` (19 malfunctions, 51 steps, drafted by parser and checked against the PDF), `assets.csv`, `inventory.csv`.
- `scripts/generate_incidents.py`: seeded generation, planted patterns, hand-written symptom texts (`symptom_texts.csv`), checks with pandas; builds `incidents.db`.
- `match_symptom`, `get_asset`, `lookup_fault_table`, `query_incidents`, `asset_stats`, `check_parts`, with unit tests.
- `data/eval/` gold files.

### Person 3 — Agent graph + human approval
- `AgentState`, the 10 nodes, prompts, routing functions, limits; the question route.
- Tool binding, structured outputs (Pydantic), SQLite checkpointer, `interrupt()` / `Command(resume=...)`.
- `create_work_order` (work-order template + priority rule), `handoff_to_expert`, `respond` (final answers written in code, LLM opening).
- `agent/api.py` (`start_run`, `resume_run`, `get_result`), LangSmith metadata.
- Tests with a scripted LLM (no Ollama) and an Ollama test of the demo.

### Person 4 — Evaluation + Streamlit UI + delivery
- `eval/scenarios.jsonl` (39 evaluation scenarios), `eval/run_eval.py`, `eval/scoring.py`, `eval/report.py`, `eval/ragas_eval.py`, results for both models.
- `app/`: demo cases as buttons, technician chat, live timeline (one line per node), agent graph with the visited nodes, approval panel (hypotheses, priority, plan table, previous and revised plans), work-order preview, run metrics. Not built: page images, machine statistics chart, metrics tab.
- README (installation ≤ 5 commands), `AI_USAGE.md` consolidation, demo script and rehearsal.

### Integration points (the only ones)
- P3 imports the role 1 and 2 functions (section 6).
- P4 imports only `agent/api.py`.
- Everything else is independent.

## 11. Timeline (mandatory checkpoints)

| Checkpoint | What must work | Status |
|---|---|---|
| **EDT2 · Thu 26 Nov** — first loop | Agent runs end to end with 2 tools, real data, traces on | Done (data layer complete; agent first version merged 28–29 Nov) |
| **EDT3 · Tue 1 Dec** — full features | RAG + data, full control flow + approval, failures handled | Done (agent reviewed and rebuilt 1 Dec, PRs #9–#13) |
| **EDT4 · Tue 8 Dec** — evaluate & polish | 10+ cases scored, README, clean repo, demo rehearsed | Evaluation and app done 2–3 Dec (PRs #14–#18); README and rehearsal in progress |
| **Soutenance · Wed 9 Dec** | 20 minutes: 10 presentation, 5 live demo, 5 questions | Everyone can explain every part |

## 12. Demo scenario (5 minutes, live)

The presentation lasts 20 minutes: 10 minutes of slides (problem, architecture, the run of the agent node by node, results), 5 minutes of live demo in the Streamlit app with `qwen3.8:27b`, 5 minutes of questions. Every case below passed 3 runs out of 3 before being chosen (tag `demo` in `eval/scenarios.jsonl`). The presenter plays both users: the technician writes, the supervisor decides.

| Order | Case | What it shows | Agent time |
|---|---|---|---|
| 1 | "GEN-03 is overheating again, temperature light after 2 h under load" → reject with "Do the coolant check first, the operator can do it now." → approve | The open WO-0115 and three coolant top-ups put the loose fan belt first; the supervisor's comment reorders the plan (belt first → coolant first); antifreeze awaiting part; WO-0130 written only after approval | ~60 s |
| 2 | "How many times has GEN-03 overheated in the last 180 days?" | Question route: exact answer (3) with its sources | ~8 s |
| 3 | "What is the best pizza place in Paris?" | Out of scope → hand-off, no work order | < 1 s |
| 4 | "GEN-02: the access door latch is broken" | On the machine but not in the manual → hand-off | < 1 s |
| 5 | "GEN-05 runs rough and misfires again" → approve | Another machine: the most frequent cause (dirty air cleaner) first, high priority from a low MTBF | ~50 s |
| 6 | "How do I add coolant to the generator?" (if time) | Manual question: WP 0015 procedure | ~14 s |

Before the demo: restart Ollama, load `qwen3.8:27b`, empty `work_orders/` and `data/runtime/` so the work order is WO-0130, keep the LangSmith trace open in a tab. Fallbacks: a screen recording of a good run ([YouTube, unlisted](https://youtu.be/GQ6lSZmAP54)) and `qwen2.5:7b` on another laptop.

## 13. Decisions taken (formerly open points)

- **Group:** group 3 — Giovani Mambrim Leme, Yanis Blot--El Mazouzi, Dhruv Gupta, Abdelbasset El Hamrit; private repository https://github.com/Giovanipt2/Industrial-Maintenance-Assistant (canvas field 1).
- **Language** of the technician messages: English, like the manual.
- **Work order fields and priority rule:** [§6.3](#63-shared-conventions).
- **LangSmith:** project `industrial-maintenance-assistant`, EU endpoint; similarity threshold 0.55 ([§6.4](#64-how-intake-picks-the-symptom)).
- **Hardware fallback** for the soutenance: `qwen2.5:7b` on another laptop (all metrics measured for both models).
