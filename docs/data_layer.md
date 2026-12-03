# Data layer (roles 1 and 2)

Knowledge base of the manual (RAG) and structured maintenance data, exposed to the agent as plain Python functions. Contracts: [Project_Definition.md §6.1](Project_Definition.md#61-contracts); how intake picks the symptom: [§6.4](Project_Definition.md#64-how-intake-picks-the-symptom).

## What is in `data/`

| Path | Content | Versioned |
|---|---|---|
| `raw/TM-9-6115-642-10.pdf` | The operator's manual (137 pages, 22 work packages) | yes |
| `processed/faults.csv` | 51 troubleshooting steps of the 19 malfunctions (WP 0009), checked against the PDF, with `cause`, `action_taken`, `parts`, `level` | yes |
| `processed/assets.csv`, `inventory.csv` | 6 generators GEN-01…06; 9 stock items (antifreeze out of stock) | yes |
| `processed/incidents.csv` → `incidents.db` | 129 synthetic records (88 corrective, 41 preventive), 2024-12-01 → `AS_OF_DATE` | yes |
| `processed/symptom_texts.csv` | Hand-written technician wording of the 88 corrective records | yes |
| `processed/chunks.jsonl` | 60 chunks of the manual (19 troubleshooting + 41 from the other WPs) | yes |
| `eval/retrieval_gold.jsonl` | 12 manual questions with expected WP, pages, reference answer | yes |
| `eval/symptom_match_calibration.jsonl` | 53 technician sentences (43 in the manual, 10 out) | yes |
| `eval/history_facts.json` | 13 exact answers about the history + 5 planted patterns with expected agent behaviour | yes |
| `index/` | ChromaDB vector index | no (rebuild) |

## Setup and rebuild

```bash
uv sync
ollama pull nomic-embed-text                     # embeddings
uv run python scripts/build_index.py             # once per machine: chunks + vector index (~2 s)
```

Only needed after a change to the PDF reader, `faults.csv` or the generator:

```bash
uv run python scripts/draft_fault_table.py       # draft of faults.csv (git-ignored), to check by hand
uv run python scripts/generate_incidents.py      # incidents.csv + .db, 19 checks, same seed = same files
uv run python scripts/export_history_facts.py    # eval/history_facts.json (computed from the CSV)
uv run python scripts/check_retrieval.py         # acceptance test: hybrid hit@3 83 % (target 80 %)
uv run python scripts/check_symptom_match.py     # match_symptom: top-1 36/43, top-3 43/43
uv run pytest                                    # 192 tests (Ollama/index tests skip if missing)
```

## How the agent uses the functions

`agent/tools.py` turns four contract functions into LLM tools with `tool(fn)`, so the LLM reads their docstrings; `diagnose_tools` (in `agent/nodes.py`) runs the calls and sends an input error (`ValueError`) back to the LLM as the tool's answer.

```python
from langchain_core.tools import tool
from industrial_maintenance_assistant.knowledge.search import search_manual
from industrial_maintenance_assistant.data_tools.tools import (
    asset_stats, lookup_fault_table, query_incidents)

DIAGNOSE_TOOLS = [tool(f) for f in (search_manual, lookup_fault_table, query_incidents, asset_stats)]
```

- **intake:** `get_asset(text)` (accepts "gen3", "generator 3", "third generator"); `match_symptom(text)` → top-3 candidates or `[]` (→ handoff); the LLM picks one of the 3 ids or none.
- **diagnose_agent:** `asset_stats` shows `open_incidents` (GEN-03's worn fan belt); cite `pages` from `search_manual`.
- **planner:** `lookup_fault_table(symptom_id)` gives the candidate steps (WP, page, parts, level).
- **executor:** `check_parts(step["parts"])`, `manual_warnings(wp)`, and `asset_stats` for the priority and duration.

## Using the agent (app, evaluation, scripts)

Everything outside the agent goes through `agent/api.py`:

```python
from industrial_maintenance_assistant.agent import api

for event in api.start_run("GEN-03 is overheating again", "demo-1"):
    print(event["node"])                      # one event per node, live
pause = event["interrupt_value"]              # last event: the approval pause
print(pause["plan"], pause["priority"])

for event in api.resume_run("demo-1", {"decision": "approve", "approver": "M. Dupont"}):
    pass
result = api.get_result("demo-1")             # status, hypotheses, plan, work_order_id, final_answer...
```

`decision` is one of `approve`, `edit` (with `edits`, a full plan), `reject` (with a `comment`) or `cancel`. `get_result(...)["status"]` is `waiting_approval`, `completed`, `answered`, `escalated`, `cancelled`, `running` or `not_found`. A question ("How many times has GEN-03 overheated in the last 180 days?") ends without a pause, with status `answered`.

Contract additions since the first version: `cause` and `parts` in fault steps, `step` in incidents, top-3 candidates in `match_symptom`, `pages` in search results, `open_incidents` in `asset_stats`.

## Known limitations

- **Symptom matching:** embeddings confuse "fails to crank" (1) with "cranks but fails to start" (2), and "stops suddenly" (4) with 3; the right one is always in the top 3, so the intake LLM must choose. Out-of-manual sentences close to the domain (e.g. a broken door latch) can pass the 0.55 threshold.
- **Search:** code-only questions (an NSN, a capacity in a table) rank low, because vectors do not "understand" codes; parts and NSN reach the agent through `lookup_fault_table` and `check_parts`. Figures are not extracted (captions only). The gold set has 12 questions.
- **Data:** the history is synthetic (planted patterns, hand-written texts). Oil top-ups use grade 15/40 (the lubrication order LO 9-6115-642-12 is not in the PDF). Five steps were set to `operator` level by hand (2.3, 9.3, 11.1, 18.3, 19.2); steps 1.2 and 10.2 are diagnostic only and never a cause.
- **"Today"** is `AS_OF_DATE` = 2026-11-30 for every count and window.
