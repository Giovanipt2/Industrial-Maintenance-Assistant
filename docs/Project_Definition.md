# Project Definition — Industrial Maintenance Assistant

Agentic AI module · Topic 3 · Version of 26 Nov 2026

This document is the shared reference for the group. Read it end to end once: every member must be able to explain the whole project at the soutenance, not only their own part.

> **Update of 26 Nov — read this first**
>
> 1. **Repository layout:** the project is a `uv` package. Code lives in `src/industrial_maintenance_assistant/` (not `src/` directly), dependencies are in `pyproject.toml` + `uv.lock` (no `requirements.txt`), and installing is `uv sync`.
> 2. **`AI_USAGE.md` must be at the repository root** (EDT1 brief). `docs/AI_Usage.md` will be moved there.
> 3. **Roles 1 and 2 are handled by one member** to build the whole data layer in one go. The roles and their contracts stay as written below.
> 4. **New shared conventions** (page numbers, reference date, cause ids, who writes where): [section 6.3](#63-shared-conventions).
> 5. **Small additions to the contracts:** `lookup_fault_table` also returns `cause`, and incidents carry the `step` of the fault table they match. Nothing was removed or renamed.
> 6. **Contract changes of 26 Nov, afternoon (data layer, Phase 4):** `lookup_fault_table` also returns `parts` (inventory items each step consumes, to pass to `check_parts`), and `match_symptom` now returns the **top-3 candidate malfunctions** instead of a single id: the `intake` LLM picks one of them or none. See [6.4](#64-how-intake-picks-the-symptom).
> 7. **Contract addition (Phase 5):** `search_manual` results also carry `pages`, every PDF page the chunk covers (a chunk can start on one page and hold the answer on the next); `page` stays the first one.
> 8. **Contract addition (Phase 7):** `asset_stats` also returns `open_incidents`, the machine's unresolved records (e.g. GEN-03's worn fan belt, replacement requested and never done), so the agent sees pending problems even when it filters `query_incidents` by symptom.
> 9. **Contract additions (agent review, 1 Dec):** `lookup_fault_table` steps also carry `level` (operator or next higher maintenance level); new code-only helper `manual_warnings(wp)` gives the WARNING / CAUTION texts the plan steps must carry (§5.1 validate).

---

## 1. The project in one paragraph

A maintenance technician describes a failure on a diesel generator ("GEN-03 is overheating again"). The agent looks up the equipment manual and the incident history of that machine, ranks the most probable causes with citations, plans the intervention from the manual's procedures, checks parts availability, and asks the supervisor for approval. Only after approval does it write the work order. If it finds no evidence, it stops and hands the case to a human expert instead of guessing.

The agent does not repair anything. It does the investigation and the paperwork.

## 2. Course requirements and how we meet them

| Requirement | Our answer |
|---|---|
| Tool use (≥ 2 tools, ≥ 1 not retrieval) | 5 tools: `search_manual` (retrieval) + `lookup_fault_table`, `query_incidents` (SQL), `asset_stats` (pandas), `check_parts` |
| Knowledge (RAG or structured source) | RAG over the manual (ChromaDB + BM25) **and** an SQLite incident database |
| Control (LangGraph or CrewAI) | LangGraph `StateGraph` with loops, branches and a pause |
| Human-in-the-loop | `interrupt()` before writing the work order (the only irreversible action) |
| Evaluation (≥ 10 cases + 1 metric) | ~20 hand-written scenarios; diagnosis accuracy, hit@3, RAGAS, etc. |
| Observability | LangSmith traces of every node (local JSONL logs as fallback) |

## 3. Scope

**In scope:** one equipment type (MEP-803A 10 kW diesel generator set), a fleet of 6 fictitious machines, one public-domain manual, synthetic history, local models only.

**Out of scope (for now):** a second equipment type, a `clarify` node that asks the technician follow-up questions, an LLM critic in `validate`, any real company data.

## 4. Data

| Source | What it is | Who builds it |
|---|---|---|
| **TM 9-6115-642-10** (PDF, 2010, US Army, public domain, "Distribution Statement A") | Operator's manual, 137 PDF pages: 22 work packages (WP) on pages 19–122. WP 0008 = index of 19 malfunctions, WP 0009 = troubleshooting procedures, WP 0012–0018 = servicing procedures, WP 0020–0022 = item lists | Already in `data/raw/` |
| `faults.csv` | The 19 malfunctions and their steps (test/inspection → corrective action), one row per step, plus per step: a short `cause` name, the action as a technician would log it, the usual parts, and the maintenance level (operator or next higher) | Drafted by a parser from WP 0009, then checked line by line against the PDF |
| `assets.csv` | 6 machines `GEN-01`…`GEN-06`: model, location, in-service date, operating hours | Roles 1+2 |
| `inventory.csv` | Items named in the manual (WP 0014, 0020–0022) plus a few higher-level parts, with fictitious quantities and lead times | Roles 1+2 |
| `incidents.csv` → `incidents.db` | ~130 synthetic records over 2 years (88 corrective + 41 quarterly preventive), from 2024-12-01 to `AS_OF_DATE`. Volume chosen so that GEN-05 (a failure every 21 ± 5 days) stands out: its MTBF is below half the fleet median | Seeded script; the symptom text of each corrective record is written once by hand (`symptom_texts.csv`), never naming the cause |
| `chunks.jsonl` | The manual cut into chunks with metadata (source of the BM25 index and of the vector index) | `scripts/build_index.py` |
| `data/eval/retrieval_gold.jsonl` | 10–15 manual questions with expected WP, pages and a reference answer | Drafted by roles 1+2, every line checked by hand |
| `data/eval/history_facts.json` | Exact answers about the history (counts, MTBF, planted patterns), computed with pandas independently of the tools | Roles 1+2 |
| `eval/scenarios.jsonl` | ~20 test scenarios with expected answers, written by hand from the manual and the two files above | P4 |

**Why tables are transcribed:** text extraction of the manual is readable, but tables come out linearised and figures only as captions. We chunk the text by work package and keep troubleshooting in a clean CSV. WP 0009 has a regular layout (`SYMPTOM` → `TEST OR INSPECTION` → `Step n.` → `CORRECTIVE ACTION`), so a parser produces a first draft that is then checked against the PDF.

**Planted patterns in the synthetic log** (each becomes a test scenario):

| Machine | Pattern |
|---|---|
| GEN-01 | Low oil pressure, then ~2 weeks later the engine stops suddenly (linked symptoms), twice in 2 years |
| GEN-02 | Normal — control machine |
| GEN-03 | **Demo case:** 3 overheating events in the last 6 months, each closed by topping up the coolant; a battery-charge incident in between noted a worn fan belt that was not replaced. The demo message is the 4th overheating: the agent should rank "loose fan belt" (symptom 11, step 5) first instead of another top-up |
| GEN-04 | Low usage, few failures |
| GEN-05 | Old, high hours: fails every ~3 weeks (low MTBF, high priority) |
| GEN-06 | New (in service Sep 2026), almost no history: diagnosis relies on the manual only |
| Fleet | Winter (Dec–Feb): more battery / fails-to-crank / cranks-but-fails-to-start cases |
| Stock | Antifreeze, used up by GEN-03's top-ups, is out of stock → "awaiting part" in the demo |

Log columns: `incident_id, date, asset_id, type, symptom_id, step, symptom_text, cause, action, parts_used, downtime_h, technician, wo_id, resolved`. No personal data (technicians are `T1`–`T4`).

## 5. Architecture

![Agent graph](diagrams/agent_graph.png)

![System architecture](diagrams/system_architecture.png)

### 5.1 Nodes

| Node | Type | What it does | Goes to |
|---|---|---|---|
| `intake` | LLM (structured output) + code | Turns free text into `asset_id`, symptom, context; checks the machine exists (`get_asset`); gets the top-3 candidate malfunctions from `match_symptom` and lets the LLM pick one of them or none (see 6.4) | `diagnose_agent`, or `handoff_to_expert` if info is missing or the symptom is not in the manual |
| `diagnose_agent` | LLM with tools (ReAct) | Decides which tools to call; returns up to 3 hypotheses, each with evidence (WP, page, incident ids) | `diagnose_tools`, `planner`, or `handoff_to_expert` |
| `diagnose_tools` | Code (`ToolNode`) | Executes tool calls and stores evidence | `diagnose_agent` |
| `planner` | LLM (structured output) | Writes the intervention plan; every step cites the manual | `executor` |
| `executor` | Code | Loops over steps: checks parts, estimates duration (MTTR from history) | itself, then `validate` |
| `validate` | Code | Every step has a valid manual reference, parts checked, safety warnings carried over; counts revisions | `human_approval`, `planner`, or `handoff_to_expert` after 2 revisions |
| `human_approval` | Code + `interrupt()` | Pauses; supervisor answers approve / edit / reject + comment / cancel | `create_work_order`, `validate`, `planner`, `respond` |
| `create_work_order` | Code | Writes `work_orders/WO-xxxx.md` + DB row. **Only reachable after approval** | `respond` |
| `handoff_to_expert` | Code | Safe exit: records why the agent stopped and what it checked; no work order | `respond` |
| `respond` | LLM or template | Final answer to the technician | end |

**Patterns used:** ReAct (diagnosis), Plan-and-Execute (intervention), human-in-the-loop (approval).

### 5.2 State (`AgentState`)

`messages, request, asset_id, equipment, symptom, symptom_id, context, evidence, hypotheses, diagnosis_status, plan, current_step, validation_errors, revision_count, tool_calls_count, approval, work_order_id, escalation_reason, final_answer`. Persisted by a SQLite checkpointer under a `thread_id`.

### 5.3 Limits and failure handling

| Failure | What happens |
|---|---|
| Unknown or missing machine | `handoff_to_expert` ("insufficient information") |
| Symptom not in the manual | `match_symptom` returns no candidate, or the `intake` LLM answers "none" → `handoff_to_expert` ("symptom not in the manual") |
| Nothing relevant found | `handoff_to_expert` ("no evidence") |
| Wrong tool or bad arguments | Error returned to the LLM; counts toward the limit |
| Diagnosis loop | Max 6 tool calls, then `handoff_to_expert` |
| Plan rejected / invalid twice | `handoff_to_expert` |
| Invalid structured output | One retry with the parser error, then `handoff_to_expert` |
| Part out of stock | Step marked "awaiting part"; supervisor decides |

## 6. Tools (contracts)

The tools are plain Python functions with fixed signatures. P3 turns the ones the LLM calls into LangChain tools (`@tool`, `bind_tools`, `ToolNode`); nodes written in code call the same functions directly.

### 6.1 Contracts

These signatures are fixed. Everyone codes against them, which is what lets us work in parallel. Paths are relative to `src/industrial_maintenance_assistant/`.

```python
# knowledge/search.py  (role 1)
def search_manual(query: str, k: int = 5) -> list[dict]:
    """-> [{chunk_id, text, wp, wp_title, page, pages, chunk_type, score}], best first.
       chunk_type: description | procedure | troubleshooting | table.
       page: first PDF page of the chunk; pages: every PDF page it covers (cite these)."""
def render_page(page: int) -> bytes:
    """PNG of a manual page, for the UI evidence cards."""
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

# agent/api.py  (P3) — the only thing the UI and the evaluation import
def start_run(message: str, thread_id: str) -> Iterator[dict]:
    """Streams events {node, update}; stops at interrupt or end."""
def resume_run(thread_id: str, decision: dict) -> Iterator[dict]:
    """decision = {decision: approve|edit|reject|cancel, comment, edits, approver}"""
def get_result(thread_id: str) -> dict:
    """-> {status, hypotheses, evidence, plan, work_order_id, escalation_reason, final_answer}"""
```

Rule: if a contract must change, the owner announces it in the group chat **before** pushing.

### 6.2 Who calls what

| Function | Called by |
|---|---|
| `search_manual`, `lookup_fault_table`, `query_incidents`, `asset_stats` | `diagnose_agent`, as LLM tools |
| `check_parts` | `executor`, in code, with the `parts` of the planned steps (from `lookup_fault_table`) |
| `match_symptom`, `get_asset` | `intake`, in code |
| `render_page` | Streamlit |
| `manual_warnings` | `executor`, in code (safety warnings of the plan steps) |
| writing a work order | `create_work_order` only, after approval; **never an LLM tool** |

Rules for the functions used as LLM tools:

1. **JSON-safe output.** Return only `str`, `int`, `float`, `bool`, `None`, lists and dicts; dates as ISO strings `YYYY-MM-DD`; no NaN, numpy or pandas types.
2. **The docstring is the tool description the LLM reads.** First line says when to use the tool; arguments are documented.
3. **Errors are messages for the LLM.** Bad input raises `ValueError` with an actionable message ("Unknown asset_id 'GEN-9'. Valid ids: GEN-01 … GEN-06"); no result returns an empty list.
4. **Work orders are never an LLM tool**: the action is irreversible, so it stays inside the graph, behind `interrupt()`.

### 6.3 Shared conventions

- **Page numbers** are 1-based PDF page numbers of `data/raw/TM-9-6115-642-10.pdf` (what `render_page` takes). Printed labels such as `0009-7` are only used in text.
- **A cause** is identified by `(symptom_id, step)` in `faults.csv`; `cause` is its short name, reused word for word in the incident log. Expected answers in the evaluation use this pair.
- **Reference date.** "Today" for the history is `AS_OF_DATE` (default `2026-11-30`, in `.env`), so counts and windows give the same answer every time.
- **Who writes where.** `incidents.db` is versioned and read-only for the tools. The agent writes work orders and checkpoints in `data/runtime/` (git-ignored). Historical work orders are numbered `WO-0001` …; new ones continue after the highest existing number.
- **Item names** in `incidents.parts_used` match `inventory.item` exactly.

### 6.4 How intake picks the symptom

Two layers, so that the decision comes from the embeddings **and** from the LLM, and the LLM cannot pick a malfunction the first layer did not propose:

1. **`match_symptom(text, k=3)`** (data layer, embeddings): ranks the 19 malfunction titles by cosine similarity with the technician's sentence. If even the best one is below `config.SYMPTOM_MATCH_THRESHOLD` (0.55), it returns `[]` → `handoff_to_expert`.
2. **`intake` LLM** (P3, structured output): receives the original sentence and the 3 candidates (title, rank, similarity) and answers one candidate `symptom_id` or `none`. Suggested instruction: *"Candidates are ranked by similarity; prefer the higher rank unless the description contradicts it. Answer none if no candidate describes the problem."* The code checks that the answer is one of the 3 ids or none (anything else → one retry, then handoff). `none` → `handoff_to_expert`.

Why: embeddings miss negation and nuance. On 43 hand-written technician sentences the right malfunction was ranked first 36 times but was **always in the top 3**; the errors were "fails to crank" (1) read as "cranks but fails to start" (2) and "stops suddenly" (4) read as 3 or 13. The LLM resolves these by reading the sentence; restricting it to the 3 candidates prevents it from inventing a malfunction. Calibration data and script: `data/eval/symptom_match_calibration.jsonl`, `scripts/check_symptom_match.py`.

## 7. Evaluation

~20 scenarios in `eval/scenarios.jsonl`: 10 diagnosis, 3 diagnosis-with-history (planted patterns), 3 history questions (exact numbers), 2–3 out-of-manual (must end in `handoff_to_expert`), 2 approval (reject with comment). Inputs come from `data/eval/` (section 4).

| Metric | Target |
|---|---|
| Diagnosis accuracy top-1 / top-3 | ≥ 70 % / ≥ 90 % |
| Retrieval hit@3 | ≥ 80 % |
| RAGAS faithfulness (with reference answers) | ≥ 0.8 |
| Context precision / recall, answer correctness | report |
| Tool selection accuracy (from traces) | ≥ 80 % |
| History questions exact match | 100 % |
| Out-of-manual cases handed off | 100 % |
| Work orders with an approval in the trace | 100 % |
| Latency and LLM calls per run | report |

Bonus: run the same set with `qwen2.5:7b` and `qwen3.8:27b` and compare.

## 8. Stack

| Layer | Choice |
|---|---|
| Python and packages | Python 3.12, `uv` (`pyproject.toml` + `uv.lock`) |
| LLM | Ollama · `qwen3.8:27b` on the M5 Pro (demo), `qwen2.5:7b` on other laptops · model name in `.env` |
| Embeddings | `nomic-embed-text` |
| Retrieval | ChromaDB (persistent) + BM25, fused with Reciprocal Rank Fusion (like TP2's `EnsembleRetriever`) |
| Structured data | SQLite + pandas |
| Orchestration | LangGraph + SQLite checkpointer |
| Observability | LangSmith (key in `.env`, never committed) |
| Evaluation | Custom metrics + RAGAS |
| UI | Streamlit |

## 9. Repository layout and ownership

```
pyproject.toml, uv.lock     roles 1+2   all dependencies (see rule 6)
.env.example                roles 1+2
AI_USAGE.md                 P4          consolidates; must stay at the root
README.md                   P4          final edit
src/industrial_maintenance_assistant/
  config.py                 roles 1+2   paths, model names, thresholds, AS_OF_DATE
  knowledge/                role 1      PDF reading, chunking, index, search_manual, render_page
  data_tools/               role 2      tools over CSV/SQLite, database build
  agent/                    P3          state, nodes, prompts, graph, api, work orders
scripts/                    roles 1+2   offline jobs: fault-table draft, index build, synthetic log, checks
data/raw/                   roles 1+2   manual PDF
data/processed/             roles 1+2   faults, assets, inventory, incidents (.csv/.db), chunks.jsonl
data/eval/                  roles 1+2   retrieval_gold.jsonl, history_facts.json (inputs for P4)
data/index/                 generated   ChromaDB (git-ignored, rebuilt by scripts/build_index.py)
data/runtime/               P3          checkpoints, work-order table (git-ignored)
work_orders/                P3          output (git-ignored except examples)
tests/                      each owner  tests of their own layer
eval/                       P4          scenarios, run_eval, results
app/                        P4          Streamlit app
docs/                       all         diagrams, this document, data_layer.md (setup), ai_usage/<role>.md
```

**Git rules (to avoid merge conflicts):**

1. Each person only edits the folders they own. Shared files (`pyproject.toml`, `uv.lock`, `AI_USAGE.md`) are edited only by their owner or through a short PR.
2. One branch per owner (`data-layer` for roles 1+2, `p3-agent`, `p4-eval-ui`), small PRs into `main`, merged at least once per session.
3. **Stubs first:** each owner pushes their functions with the exact signatures returning hard-coded sample data. Everyone can then work against real imports while the implementation progresses.
4. Each PR is reviewed by one other member. This also spreads knowledge for the soutenance.
5. Each owner writes their AI-usage notes in `docs/ai_usage/<role>.md`; Person 4 merges them into `AI_USAGE.md` at the end of each session (it is graded at 20 % and checked against Git history).
6. **Dependencies:** all the libraries of every layer are added on day 1 by roles 1+2 with `uv add`. If you need another one, ask, or open a PR that touches only `pyproject.toml` and `uv.lock`. Never edit `uv.lock` by hand; on a conflict, take the version from `main` and run `uv lock`. Install with `uv sync`, run with `uv run ...`.

## 10. Task split (4 people)

Each role owns one layer end to end and touches the others only through the contracts in section 6. Since 26 Nov, roles 1 and 2 are handled by one member.

### Role 1 — Knowledge base (manual + RAG)
- Extraction with PyMuPDF; cleaning (headers, footers, hyphenation, a few OCR typos).
- Chunking by work package; metadata (`wp, wp_title, page, chunk_type`); ChromaDB + BM25 hybrid index.
- `search_manual`, `render_page`.
- **Acceptance test:** WPs found = 22, hybrid hit@3 ≥ 80 % on the gold questions (also measured for BM25 alone and vectors alone); fallback: hand-transcribe WP 0008, 0009, 0012–0018 to Markdown.
- Owns `config.py`, `.env.example`, `pyproject.toml`/`uv.lock`, Ollama setup instructions.
- Provides `data/eval/retrieval_gold.jsonl` to Person 4.

### Role 2 — Structured data + data tools
- `faults.csv` (19 malfunctions, drafted by parser and checked against the PDF), `assets.csv`, `inventory.csv`.
- `scripts/generate_incidents.py`: seeded generation, planted patterns, hand-written symptom texts (`symptom_texts.csv`), checks with pandas; builds `incidents.db`.
- `match_symptom`, `get_asset`, `lookup_fault_table`, `query_incidents`, `asset_stats`, `check_parts`, with unit tests.
- Provides `data/eval/history_facts.json` (planted patterns and exact answers) to Person 4.

### Person 3 — Agent graph + human approval
- `AgentState`, all 10 nodes, prompts, routing functions, limits.
- Tool binding (`bind_tools`, `ToolNode`), structured outputs (Pydantic), SQLite checkpointer, `interrupt()` / `Command(resume=...)`.
- `create_work_order` (WO template + priority rule), `handoff_to_expert`, `respond`.
- `agent/api.py` (`start_run`, `resume_run`, `get_result`), LangSmith tracing, a small CLI for testing.
- Model smoke test: tool calling with `qwen3.8:27b` and `qwen2.5:7b`.

### Person 4 — Evaluation + Streamlit UI + delivery
- `eval/scenarios.jsonl` (~20 cases, hand-written from the manual + `data/eval/`).
- `eval/run_eval.py`: runs scenarios through `api.py`, computes all metrics, RAGAS with reference answers, model comparison table.
- `app/` Streamlit: technician chat, live node progress, evidence cards with page images, machine stats chart, plan table, approval buttons, work order preview, metrics tab.
- README (installation ≤ 5 commands), `AI_USAGE.md` consolidation, demo script and rehearsal.

### Integration points (the only ones)
- P3 imports the role 1 and 2 functions (section 6).
- P4 imports only `agent/api.py` (and `render_page` for images).
- Everything else is independent.

## 11. Timeline (mandatory checkpoints)

| Checkpoint | What must work | Roles 1+2 | P3 | P4 |
|---|---|---|---|---|
| **EDT2 · Thu 26 Nov** — first loop | Agent runs end to end with 2 tools, real data, traces on | Stubs first (so P3 can import the final signatures), then `faults.csv`, `lookup_fault_table`, index + `search_manual` | `intake → diagnose (ReAct) → respond` + LangSmith | 10 scenarios drafted, Streamlit skeleton calling `start_run` |
| **EDT3 · Tue 1 Dec** — full features | RAG + data, full control flow + approval, failures handled | Synthetic log complete, `query_incidents`, `asset_stats`, `check_parts`, `render_page`, acceptance test, `data/eval/` files | Full graph incl. planner, executor, validate, approval, WO, handoff | Approval panel, evidence cards, ~20 scenarios |
| **EDT4 · Tue 8 Dec** — evaluate & polish | 10+ cases scored, README, clean repo, demo rehearsed | Retrieval tuning, data checks, fixes | Prompt tuning, model comparison | Metrics report, README, AI_USAGE, rehearsal |
| **Soutenance · Wed 9 Dec** | 15-min live demo + individual questions | Everyone can explain every part | | |

## 12. Demo scenario (15 min)

1. Context and architecture with the two diagrams (2 min).
2. `GEN-03` overheating: diagnosis with citations and history → plan → supervisor rejects ("check stock first") → revised plan → approval → `WO-xxxx.md` (7 min).
3. Out-of-manual symptom → `handoff_to_expert` (2 min).
4. Metrics table and LangSmith trace (3 min), 1 min margin.

## 13. Open points to settle as a group

- Group name, members, private repository URL (canvas field 1), who takes P3 and P4, and how the fourth member helps now that roles 1 and 2 are merged.
- Language of the technician messages in the demo (recommended: English, like the manual).
- Work order fields and the priority rule.
- LangSmith account; similarity thresholds (set after the acceptance test).
- Hardware fallback for the soutenance (run with `qwen2.5:7b` on another laptop).
