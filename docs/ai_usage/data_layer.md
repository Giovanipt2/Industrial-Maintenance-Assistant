# AI usage — Data layer (roles 1 and 2)

Log of the AI assistance used to build the knowledge base and the data tools.
One entry per phase of the work plan (`docs/ai_usage/prompt_data_layer.md`).
Person 4 consolidates these entries into `AI_USAGE.md`.

## 2026-11-26 — Phase 0: Repository setup
- Tool: Claude Code (Claude Opus 5.5)
- Asked for: a reproducible `uv` environment, central configuration and the folder skeleton of the data layer.
- AI produced: `pyproject.toml` (description, runtime/dev/eval dependencies, ruff and pytest settings), `uv.lock`, `.gitignore` additions, `.env.example`, `config.py` (paths, models, `AS_OF_DATE`, retrieval settings, thresholds), `knowledge/` and `data_tools/` packages, `tests/conftest.py` (skips `ollama` tests when the server is down), this log; moved `docs/AI_Usage.md` to `AI_USAGE.md`. A first attempt that included the MCP libraries was reverted after the group dropped MCP.
- Checked or changed by the user: TODO (user)

## 2026-11-26 — Phase 1: Contracts and stubs
- Tool: Claude Code (Claude Opus 5.5)
- Asked for: the final signatures, return types and docstrings of the 8 contract functions, with stubs, so that Person 3 can build the agent against them today.
- AI produced: `knowledge/search.py` (`ManualChunk`, `search_manual` stub with two passages copied from PDF pages 77 and 105, real `render_page`), `data_tools/tools.py` (`Asset`, `FaultStep`, `Incident`, `LastIntervention`, `AssetStats`, `PartAvailability`; stubs of the 6 data functions, `lookup_fault_table(11)` returning the 5 real steps of page 77), `tests/data_tools/test_contracts.py` (exact keys, exact types, strict JSON). Checked that the functions wrap as LangChain tools and found that `ToolNode` needs `handle_tool_errors=True` for `ValueError` to reach the LLM.
- Checked or changed by the user: TODO (user)

## 2026-11-26 — Phase 2: Reading and cleaning the PDF
- Tool: Claude Code (Claude Opus 5.5)
- Asked for: a reader that extracts the work-package pages of the manual, removes page furniture and joins hyphenated words, plus the WP titles.
- AI produced: `knowledge/pdf_reader.py` (`PageText`, `read_manual`, `clean_page_text` with `OCR_FIXES`, `wp_titles`), `tests/knowledge/test_pdf_reader.py` (8 tests). Measured the noise on the real PDF first (WP 0007 border extracted as runs of "F", 175 line-end hyphenations, 3 manual typos) and chose PyMuPDF's default text mode over `sort=True` (the latter puts two columns on one line on 46 of 88 pages).
- Decided by the user: also join upper-case words broken at a line end ("CUR-|RENT"), fix a fourth manual typo ("operate and mainte the"), and keep the two contract details proposed in Phase 1 (`failures_by_symptom` keyed by symptom text, `last_intervention.symptom` None for preventive records).
- Checked or changed by the user: TODO (user)

## 2026-11-26 — Phase 3: Fault table and catalogues
- Tool: Claude Code (Claude Opus 5.5)
- Asked for: a parser that drafts the fault table from WP 0009, a line-by-line check against the rendered pages, the hand-written cause/action/parts columns, and the fleet and inventory files.
- AI produced: `scripts/draft_fault_table.py` (state machine over WP 0009, systems from the WP 0008 index), `data/processed/faults.csv` (51 steps, 19 symptoms), `assets.csv` (6 machines), `inventory.csv` (9 items, NSN from WP 0022), `tests/data_tools/test_data_files.py` (9 tests). Compared the draft with PNG renders of pages 71–81: no text correction was needed. Wrote `cause`, `action_taken` and `parts` for every step and set `level` to operator on 5 steps where the named cause is fixed by the operator and the next level is only the fallback.
- Decided by the user: reviewed the cause table and kept it; kept the 5 `level` changes (2.3, 9.3, 11.1, 18.3, 19.2); kept the implied actions of 7.2 and 18.2; steps 1.2 and 10.2 (diagnostic only) must never be drawn as the root cause of an incident in Phase 6; kept oil grade 15/40 for top-ups and the item names "Engine oil 10/15/40 (MIL-L-2104)" (the PDF prints "OEA HDO", the plan said "OE/HDO"); kept the fictitious fleet and stock values.
- Checked or changed by the user: TODO (user)

## 2026-11-26 — Phase 4: Catalogue tools
- Tool: Claude Code (Claude Opus 5.5)
- Asked for: real `get_asset`, `match_symptom`, `lookup_fault_table` and `check_parts` over the Phase 3 files, cached loaders, a read-only connection to the incident log, and a calibrated similarity threshold.
- AI produced: `data_tools/store.py` (`load_faults`, `load_assets`, `load_inventory` with `lru_cache`; `connect_incidents` read-only, not cached because sqlite3 connections should not cross threads), the four functions in `data_tools/tools.py`, `tests/data_tools/test_catalog_tools.py` (19 tests, 4 need Ollama), embedding prefixes in `config.py`. Calibrated `match_symptom` on 12 hand-written technician sentences: embedding each malfunction as "title + test texts" (the plan) gave 7/10 and tied the demo case (overheating) with symptom 2; the title alone gave 8/10 with a wider gap to out-of-manual sentences (best in-manual ≥ 0.604, out-of-manual ≤ 0.500). Proposed threshold 0.55.
- Decided by the user: embed the title only (variant B); widen the calibration; accept "generator 3" and ordinals ("third generator") in `get_asset`; use numpy (added with `uv add`); add `parts` to `lookup_fault_table` (contract addition proposed by the AI after it found that the planner could not know inventory names).
- Wider calibration (43 in-manual sentences over the 19 symptoms, 10 out-of-manual): top-1 36/43, top-3 43/43; errors concentrated on symptoms 1 (read as 2), 4 (read as 3 or 13) and 6. Thresholds 0.54–0.59 all keep the 36 correct matches and reject 9/10 out-of-manual sentences; kept 0.55.
- Decided by the user after discussing three options (intake LLM picks among all 19; hand-written symptom descriptions, rejected for overfitting risk; top-k candidates): `match_symptom` returns the top-3 candidates (contract change) and the intake LLM picks one of them or none. The calibration set and a script to reproduce it were saved (`data/eval/symptom_match_calibration.jsonl`, `scripts/check_symptom_match.py`). README and Project_Definition updated (contracts §6.1, intake §5.1 and §6.4, failure handling §5.3).
- Checked or changed by the user: TODO (user)

## 2026-11-26 — Phase 5: Knowledge base, index and search
- Tool: Claude Code (Claude Opus 5.5)
- Asked for: chunking of the manual, a hybrid index (ChromaDB + BM25), the real `search_manual` with Reciprocal Rank Fusion, a 12-question retrieval gold set and an acceptance test (target: hybrid hit@3 ≥ 80 %).
- AI produced: `knowledge/chunking.py` (19 troubleshooting chunks built from `faults.csv`; other WPs cut before each run of upper-case heading lines and packed into 250–600 words; 60 chunks in `data/processed/chunks.jsonl`), `knowledge/index.py` (Chroma with cosine distance and nomic-embed-text, BM25Okapi, code-preserving tokenizer, `rank_bm25`, `rank_vector`), the real `search_manual` (RRF, k = 60, 20 candidates per retriever), `scripts/build_index.py`, `scripts/check_retrieval.py`, `data/eval/retrieval_gold.jsonl` (12 questions written from the pages, `verified: false`), `tests/knowledge/test_chunking.py` and `test_search.py`, a `search_index` skip fixture. "Figure" chunks were dropped: no chunk starts with a caption, so the chunk type comes from the WP map only.
- Results on the gold set: hit@3 by WP — BM25 58 %, vector 75 %, hybrid 83 % (target met); MRR 0.490 / 0.632 / 0.696. hit@3 by page was only 50 % because `page` is where a chunk starts; after adding `pages` it is 58 / 75 / 83 %.
- Decided by the user: add `pages` (every page a chunk covers) to `search_manual` results (contract addition; troubleshooting spans read from the PDF text, since faults.csv only keeps each step's first page); keep RRF unweighted — code-only queries (NSN) rank low, but parts and NSN reach the agent through `lookup_fault_table` and `check_parts`; revisit if the evaluation shows retrieval misses on such queries.
- Checked or changed by the user: TODO (user)

## 2026-11-26 — Phase 6: Synthetic incident log and SQLite database
- Tool: Claude Code (Claude Opus 5.5).
- Asked for: a seeded generator of the incident log with the planted patterns, a validation step, `incidents.csv` and `incidents.db`.
- AI produced: `data_tools/database.py` (`build_database`: typed table, two indexes, temporary file replaced at the end), `scripts/generate_incidents.py` (`--seed`, `--db-only`; quarterly PMCS, weighted symptoms with a winter factor, planted GEN-03 / GEN-01 / GEN-05 / GEN-06 patterns, `validate_log` with 19 checks), `data/processed/incidents.csv` and `incidents.db` (129 records: 88 corrective, 41 preventive), `data/processed/symptom_texts.csv` (the 88 technician sentences, written by the AI assistant: observed symptom and context only, never the cause), `tests/data_tools/test_incident_log.py` (10 tests). Found that the plan's per-machine table (~102 correctives) contradicted its total (~150) and made the GEN-05 MTBF check fail; the validation also caught that the planted incidents must count inside the per-machine totals.
- Decided by the user: ~15 correctives for GEN-01/02/03 (planted included), 6 for GEN-04, GEN-05 every 21 ± 5 days, 1 for GEN-06 (README and Project_Definition updated to ~130 records). The planned rewrite of symptom texts by the local LLM (qwen3.8:27b) was tried and dropped: its sentences repeated the same invented panel readings, sometimes added misleading observations, and were not reproducible even with a fixed seed. The user chose hand-written texts instead (done once; the whole log is now reproducible).
- Random draws never use steps 1.2 and 10.2 (Phase 3 decision), nor "Loose fan belt" for GEN-03 or symptoms 4 and 10 for GEN-01, so that the planted patterns stay clear.
- Results: all 19 validation checks pass; GEN-05 MTBF 20.3 days vs fleet median 45.6; symptoms 1, 2, 12 are 35 % of winter correctives vs 18 % the rest of the year; same seed → same CSV (texts included) and same database (identical SHA-256).
- Checked or changed by the user: TODO (user)

## 2026-11-26 — Phase 7: History tools
- Tool: Claude Code (Claude Opus 5.5)
- Asked for: real `query_incidents` (parameterised SQL, newest first) and `asset_stats` (pandas over a look-back window ending at `AS_OF_DATE`) over `incidents.db`, with input validation and tests.
- AI produced: both functions in `data_tools/tools.py` (one fixed SQL text with NULL-safe optional filters, so user input never enters the SQL; `resolved` as bool; MTBF, MTTR, failures by symptom, last intervention, repeat-failure flag within `REPEAT_FAILURE_DAYS`); helpers `_known_asset` (same loose ids as `get_asset`, error listing the valid ids), `_parse_date`, `_history`; `tests/data_tools/test_history_tools.py` (16 tests, expected values computed from `incidents.csv`, independently of the tools).
- Found that the open fan-belt incident of GEN-03 (symptom 12) is invisible when the agent filters `query_incidents` by the overheating symptom and reads `asset_stats`; decided by the user: add `open_incidents` to `asset_stats` (contract addition, Project_Definition §6.1 and README updated).
- Results: GEN-03 over 180 days: 3 overheating events, repeat_failure true, one open incident (the fan belt); GEN-05 MTBF 20.2 days vs GEN-02 32.2 (365 days); GEN-06 MTBF None; 103 tests pass.
- Checked or changed by the user: TODO (user)

## 2026-11-26 — Phase 8: Evaluation data and delivery
- Tool: Claude Code (Claude Opus 5.5)
- Asked for: exact answers about the history for the evaluation, final checks with the verified gold set, a one-page data-layer guide and the delivery pull request.
- AI produced: `scripts/export_history_facts.py` and `data/eval/history_facts.json` (13 facts computed with pandas directly from `incidents.csv`, `verified: false`, plus 5 planted patterns with their incident ids and the behaviour expected from the agent; a regenerated fact keeps its `verified` flag if its answer did not change), `docs/data_layer.md` (data files, setup and rebuild commands, how Person 3 uses the functions as tools, known limitations), links to it in README and Project_Definition.
- Checks: the 13 facts agree with `query_incidents` / `asset_stats` (two independent computations); retrieval with the verified gold set: hybrid hit@3 83 % (BM25 58 %, vector 75 %), MRR 0.696; symptom matching top-1 36/43, top-3 43/43; the generator and `--db-only` reproduce the committed CSV and database byte for byte; 103 tests pass; ruff clean.
- Checked or changed by the user: TODO (user)

## 2026-12-01 — Restoring the data layer after the agent merge
- Tool: Claude Code (Claude Opus 5.5)
- Asked for: pull the agent work merged on `main` (20 commits, 28–29 Nov), review it against the plan and keep only the agent code; restore everything else to the reviewed data layer.
- AI found: the merge had replaced the checked data files (`faults.csv`, `incidents.csv`, `inventory.csv`, `assets.csv`, `incidents.db`) with earlier placeholder versions (invented troubleshooting steps, pages like "9-4"), replaced `data_tools/tools.py` and `generate_incidents.py`, moved `knowledge/` and `data_tools/` out of the package, removed `.gitignore` rules and committed generated files; 48 tests failed and 21 errored.
- AI produced: every non-agent file restored from the last reviewed commit (`a4ba576`), single package layout back (`industrial_maintenance_assistant.{knowledge,data_tools,agent}`), stray files removed (`all.txt`, `scripts/all.py`, `docs/AI_Usage.md`, flat `src/` modules); the agent code kept, with its imports pointed at the package and its config constants. 103 tests pass again; the agent graph compiles with its 10 nodes.
- Checked or changed by the user: chose the single package layout and to keep only the agent code from the merge.

## 2026-12-01 — Agent review, step 1: data-layer additions
- Tool: Claude Code (Claude Opus 5.5)
- Asked for: the data-layer additions of the agent review plan (approved by the user): who performs each fault step, the manual's safety warnings for the plan steps, and the agent's configuration constants.
- AI produced: `level` in `lookup_fault_table` steps (contract addition); `knowledge/search.py::manual_warnings(wp)` (WARNING / CAUTION blocks read from the chunks, without duplicates; a block ends at a heading, step number, figure caption or subtitle, and is cut after its last sentence that states a consequence with a modal verb, because in the PMCS tables the next cell runs on); `config.py`: `WORK_ORDERS_DB`, `PRIORITY_MTBF_DAYS`, `MAX_HYPOTHESES`, `TOOL_RESULT_MAX_CHARS`, `MAX_WARNINGS_PER_STEP`, `OLLAMA_NUM_CTX` 16384, `LLM_REASONING = False` (user decision: the model's built-in thinking stays off so that measured quality comes from our system); 4 tests; Project_Definition §6.1, §6.2 and update note 9.
- Checked or changed by the user: TODO (user)
