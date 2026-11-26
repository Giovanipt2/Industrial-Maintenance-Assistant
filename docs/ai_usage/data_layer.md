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
