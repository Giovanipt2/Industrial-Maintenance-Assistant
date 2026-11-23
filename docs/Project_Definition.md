# Project Definition — Industrial Maintenance Assistant

Agentic AI module · Topic 3 · Version of 23 Nov 2026

This document is the shared reference for the group. Read it end to end once: every member must be able to explain the whole project at the soutenance, not only their own part.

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
| **TM 9-6115-642-10** (PDF, 2010, US Army, public domain, "Distribution Statement A") | Operator's manual: 22 work packages (WP). WP 0008 = index of 19 malfunctions, WP 0009 = troubleshooting procedures, WP 0012–0018 = servicing procedures, WP 0020–0022 = item lists | Downloaded: https://www.liberatedmanuals.com/TM-9-6115-642-10.pdf |
| `faults.csv` | The 19 malfunctions and their steps (test/inspection → corrective action), transcribed by hand from WP 0008/0009 | Group |
| `assets.csv` | 6 machines `GEN-01`…`GEN-06`: model, location, operating hours, in-service date | Group |
| `incidents.db` (from `incidents.csv`) | ~200 synthetic records over 2 years (≈150 corrective + ≈48 preventive) | Seeded script; the LLM only rewrites symptom text |
| `inventory.csv` | Parts and consumables named in WP 0020–0022, with fictitious quantities | Group |
| `eval/scenarios.jsonl` | ~20 test scenarios with expected answers, written by hand from the manual | Group |

**Why tables are transcribed by hand:** text extraction of the manual is readable, but tables come out linearised and figures only as captions. We chunk the text by work package and keep troubleshooting in a clean CSV.

**Planted patterns in the synthetic log** (each becomes a test scenario):

| Machine | Pattern |
|---|---|
| GEN-01 | Low oil pressure, then ~2 weeks later the engine stops suddenly (linked symptoms) |
| GEN-02 | Normal — control machine |
| GEN-03 | **Demo case:** 4 overheating events in 6 months; the first 3 were "coolant topped up", the 4th reveals the real cause |
| GEN-04 | Low usage, few failures |
| GEN-05 | Old, high hours: fails every ~3 weeks (low MTBF, high priority) |
| GEN-06 | New, almost no history: diagnosis relies on the manual only |
| Fleet | Winter (Dec–Feb): more battery / fails-to-crank cases |
| Stock | One frequently used consumable is low in stock → "awaiting part" in the demo |

Log columns: `incident_id, date, asset_id, type, symptom_id, symptom_text, cause, action, parts_used, downtime_h, technician, wo_id, resolved`. No personal data (technicians are `T1`–`T4`).

## 5. Architecture

![Agent graph](diagrams/agent_graph.png)

![System architecture](diagrams/system_architecture.png)

### 5.1 Nodes

| Node | Type | What it does | Goes to |
|---|---|---|---|
| `intake` | LLM (structured output) + code | Turns free text into `asset_id`, symptom, context; checks the machine exists; maps the symptom to one of the 19 malfunctions | `diagnose_agent`, or `handoff_to_expert` if info is missing |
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
| Nothing relevant found | `handoff_to_expert` ("no evidence") |
| Wrong tool or bad arguments | Error returned to the LLM; counts toward the limit |
| Diagnosis loop | Max 6 tool calls, then `handoff_to_expert` |
| Plan rejected / invalid twice | `handoff_to_expert` |
| Invalid structured output | One retry with the parser error, then `handoff_to_expert` |
| Part out of stock | Step marked "awaiting part"; supervisor decides |

## 6. Tools (contracts)

These signatures are fixed. Everyone codes against them, which is what lets us work in parallel.

```python
# src/knowledge/search.py  (Person 1)
def search_manual(query: str, k: int = 5) -> list[dict]:
    """-> [{chunk_id, text, wp, wp_title, page, chunk_type, score}]"""
def render_page(page: int) -> bytes:
    """PNG of a manual page, for the UI evidence cards."""

# src/data_tools/tools.py  (Person 2)
def match_symptom(text: str) -> tuple[int | None, float]:
    """-> (symptom_id, similarity) used by intake."""
def get_asset(asset_id: str) -> dict | None
def lookup_fault_table(symptom_id: int | None = None, symptom: str | None = None) -> list[dict]:
    """-> [{symptom_id, symptom, step, test_or_inspection, corrective_action, wp, page}]"""
def query_incidents(asset_id: str, symptom_id: int | None = None,
                    since: str | None = None, limit: int = 20) -> list[dict]
def asset_stats(asset_id: str, window_days: int = 365) -> dict:
    """-> {failures_last_window, failures_by_symptom, mtbf_days, mttr_hours,
           last_intervention, repeat_failure}"""
def check_parts(parts: list[str]) -> list[dict]:
    """-> [{item, in_stock, quantity, lead_time_days}]"""

# src/agent/api.py  (Person 3) — the only thing the UI and the evaluation import
def start_run(message: str, thread_id: str) -> Iterator[dict]:
    """Streams events {node, update}; stops at interrupt or end."""
def resume_run(thread_id: str, decision: dict) -> Iterator[dict]:
    """decision = {decision: approve|edit|reject|cancel, comment, edits, approver}"""
def get_result(thread_id: str) -> dict:
    """-> {status, hypotheses, evidence, plan, work_order_id, escalation_reason, final_answer}"""
```

Rule: if a contract must change, the owner announces it in the group chat **before** pushing.

## 7. Evaluation

~20 scenarios in `eval/scenarios.jsonl`: 10 diagnosis, 3 diagnosis-with-history (planted patterns), 3 history questions (exact numbers), 2–3 out-of-manual (must end in `handoff_to_expert`), 2 approval (reject with comment).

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
| LLM | Ollama · `qwen3.8:27b` on the M5 Pro (demo), `qwen2.5:7b` on other laptops · model name in `.env` |
| Embeddings | `nomic-embed-text` |
| Retrieval | ChromaDB (persistent) + BM25 |
| Structured data | SQLite + pandas |
| Orchestration | LangGraph + SQLite checkpointer |
| Observability | LangSmith (key in `.env`, never committed) |
| Evaluation | Custom metrics + RAGAS |
| UI | Streamlit |

## 9. Repository layout and ownership

```
README.md                  P4 (final edit)      AI_USAGE.md        P4 (consolidates)
requirements.txt           P1 (others append)   .env.example       P1
src/config.py              P1   paths, model names, thresholds
src/knowledge/             P1   ingest, chunking, index, search_manual, render_page
src/data_tools/            P2   tools over CSV/SQLite
scripts/generate_incidents.py   P2
data/raw/                  P1   manual PDF
data/processed/            P2   faults.csv, assets.csv, inventory.csv, incidents.csv/db
src/agent/                 P3   state, nodes, prompts, graph, api, work orders
work_orders/               P3   output (git-ignored except examples)
eval/                      P4   scenarios, run_eval, results
app/                       P4   Streamlit app
docs/                      all  diagrams, this document, ai_usage/personN.md
```

**Git rules (to avoid merge conflicts):**

1. Each person only edits the folders they own. Shared files (`requirements.txt`, `AI_USAGE.md`) are edited only by their owner, by append, or through a short PR.
2. One branch per person (`p1-knowledge`, `p2-data`, `p3-agent`, `p4-eval-ui`), small PRs into `main`, merged at least once per session.
3. **Stubs first:** on day 1, each owner pushes their functions with the exact signatures returning hard-coded sample data. Everyone can then work against real imports while the implementation progresses.
4. Each PR is reviewed by one other member. This also spreads knowledge for the soutenance.
5. Each person writes their AI-usage notes in `docs/ai_usage/personN.md`; Person 4 merges them into `AI_USAGE.md` at the end of each session (it is graded at 20 % and checked against Git history).

## 10. Task split (4 people)

Each role owns one layer end to end and touches the others only through the contracts in section 6.

### Person 1 — Knowledge base (manual + RAG)
- Download the manual; extraction with PyMuPDF; cleaning (headers, footers, OCR typos).
- Chunking by work package; metadata (`wp, wp_title, page, chunk_type`); ChromaDB + BM25 hybrid index.
- `search_manual`, `render_page`.
- **Acceptance test before EDT2:** WPs found = 22, hit@3 ≥ 8/10 on known questions; fallback: hand-transcribe WP 0008, 0009, 0012–0018 to Markdown.
- Owns `src/config.py`, `.env.example`, `requirements.txt`, Ollama setup instructions (install in ≤ 5 commands).
- Provides 10 retrieval questions with expected WP/page to Person 4.

### Person 2 — Structured data + data tools
- Transcribe WP 0008/0009 into `faults.csv` (19 malfunctions); write `assets.csv` and `inventory.csv`.
- `scripts/generate_incidents.py`: seeded generation, planted patterns, LLM rewrite of symptom text, checks with pandas; build `incidents.db`.
- `match_symptom`, `get_asset`, `lookup_fault_table`, `query_incidents`, `asset_stats`, `check_parts`, with unit tests.
- Provides the planted patterns and exact history answers to Person 4.

### Person 3 — Agent graph + human approval
- `AgentState`, all 10 nodes, prompts, routing functions, limits.
- Tool binding (`bind_tools`, `ToolNode`), structured outputs (Pydantic), SQLite checkpointer, `interrupt()` / `Command(resume=...)`.
- `create_work_order` (WO template + priority rule), `handoff_to_expert`, `respond`.
- `src/agent/api.py` (`start_run`, `resume_run`, `get_result`), LangSmith tracing, a small CLI for testing.
- Model smoke test: tool calling with `qwen3.8:27b` and `qwen2.5:7b`.

### Person 4 — Evaluation + Streamlit UI + delivery
- `eval/scenarios.jsonl` (~20 cases, hand-written from the manual + inputs from P1 and P2).
- `eval/run_eval.py`: runs scenarios through `api.py`, computes all metrics, RAGAS with reference answers, model comparison table.
- `app/` Streamlit: technician chat, live node progress, evidence cards with page images, machine stats chart, plan table, approval buttons, work order preview, metrics tab.
- README (installation ≤ 5 commands), `AI_USAGE.md` consolidation, demo script and rehearsal.

### Integration points (the only ones)
- P3 imports P1 and P2 functions (section 6).
- P4 imports only `src/agent/api.py` (and P1's `render_page` for images).
- Everything else is independent.

## 11. Timeline (mandatory checkpoints)

| Checkpoint | What must work | P1 | P2 | P3 | P4 |
|---|---|---|---|---|---|
| **EDT2 · Thu 26 Nov** — first loop | Agent runs end to end with 2 tools, real data, traces on | Index + `search_manual` | `faults.csv`, `assets.csv`, `lookup_fault_table`, `query_incidents` | `intake → diagnose (ReAct) → respond` + LangSmith | 10 scenarios drafted, Streamlit skeleton calling `start_run` |
| **EDT3 · Tue 1 Dec** — full features | RAG + data, full control flow + approval, failures handled | Acceptance test passed, `render_page` | Synthetic log complete, `asset_stats`, `check_parts` | Full graph incl. planner, executor, validate, approval, WO, handoff | Approval panel, evidence cards, ~20 scenarios |
| **EDT4 · Tue 8 Dec** — evaluate & polish | 10+ cases scored, README, clean repo, demo rehearsed | Retrieval tuning | Data checks, fixes | Prompt tuning, model comparison | Metrics report, README, AI_USAGE, rehearsal |
| **Soutenance · Wed 9 Dec** | 15-min live demo + individual questions | Everyone can explain every part | | | |

## 12. Demo scenario (15 min)

1. Context and architecture with the two diagrams (2 min).
2. `GEN-03` overheating: diagnosis with citations and history → plan → supervisor rejects ("check stock first") → revised plan → approval → `WO-xxxx.md` (7 min).
3. Out-of-manual symptom → `handoff_to_expert` (2 min).
4. Metrics table and LangSmith trace (3 min), 1 min margin.

## 13. Open points to settle as a group

- Group name, members, private repository URL (canvas field 1) and who takes which role.
- Language of the technician messages in the demo (recommended: English, like the manual).
- Work order fields and the priority rule.
- LangSmith account; similarity thresholds (set after P1's acceptance test).
- Hardware fallback for the soutenance (run with `qwen2.5:7b` on another laptop).
