# AI usage declaration

Industrial Maintenance Assistant · Agentic AI module, IMT Mines Alès · Group 3

This file declares every use of generative AI in the project, as the EDT1 brief asks: the tools (1), what we asked for in each phase and why (2), the prompts that shaped the project (3), what we kept, changed or rejected and how we checked it (4), what the group designed itself (5), and each member's contribution (6). The appendix holds the full log, phase by phase.

During the project the notes were written as we went, one entry per phase, in `docs/ai_usage/` (data layer, agent, evaluation and app) and committed with the work, so the Git history shows how they evolved. They are consolidated here; the last versions of those files stay in the history: [data_layer.md](https://github.com/Giovanipt2/Industrial-Maintenance-Assistant/blob/9fa10c3/docs/ai_usage/data_layer.md), [agent.md](https://github.com/Giovanipt2/Industrial-Maintenance-Assistant/blob/9fa10c3/docs/ai_usage/agent.md), [eval_ui.md](https://github.com/Giovanipt2/Industrial-Maintenance-Assistant/blob/9fa10c3/docs/ai_usage/eval_ui.md), and the full work-plan prompt of the data layer, in Portuguese: [prompt_data_layer.md](https://github.com/Giovanipt2/Industrial-Maintenance-Assistant/blob/9fa10c3/docs/ai_usage/prompt_data_layer.md).

Sections marked **[Name]** are written by each member for their own work.

## Contents

1. [Tools](#1-tools)
2. [Approach by phase](#2-approach-by-phase)
3. [Key prompts](#3-key-prompts)
4. [Kept, changed or rejected](#4-kept-changed-or-rejected)
5. [Original contributions](#5-original-contributions)
6. [Individual contributions](#6-individual-contributions)
7. [Appendix: full log](#appendix-full-log)

## 1. Tools

| Tool | Model or version | Used by | What for |
|---|---|---|---|
| **Claude Code** (CLI and VS Code extension) | Claude Opus 5.5 | Giovani | Data layer (Phases 0–8), restoring it after the agent merge, the review and rewrite of the agent, the evaluation, the Streamlit app, the documentation, the diagram edits; explanations of the code and of the design choices along the way |
| **Claude app** (claude.ai chat), with the Canva integration | Claude Opus 5.5 | Giovani | Ideation and refinement of the project with the ideas of the group: the project definition, the `CLAUDE.md` rules and the work-plan prompt of the data layer; the two diagrams, drawn in Canva and later updated from a prompt prepared with Claude Code |
| **Streamlit's `developing-with-streamlit` agent skill** | Shipped with Streamlit 1.67 | Giovani (through Claude Code) | Guidance for the app fixes: `st.table`, live text input, scrolling containers, testing the running app |
| **Cline** (coding assistant) | **NVIDIA Nemotron 120B** | Abdelbasset | AI-assisted development of the data-layer tools and the LangGraph agent; implementation support, code review, debugging, refactoring and compatibility fixes. |
| **Claude Code** | Claude Opus 5.5 | Yanis | A PowerPoint file with the layout of the presentation and its graph figures, imported into Canva, to save time on the formatting of the slides |
| **Gemini AI** | Free version | Dhruv | Understanding concepts, validating design ideas, helping with design decisions, and structuring/creating presentation slides |

Local models also appear *inside* the system, not as development tools: `qwen3.8:27b` and `qwen2.5:7b` run the agent through Ollama, `nomic-embed-text` makes the embeddings, and `qwen3.8:27b` is the judge of the RAGAS faithfulness metric. Once, `qwen3.8:27b` was tried as a writing aid for the synthetic symptom texts; that use was rejected ([§4](#4-kept-changed-or-rejected)).

## 2. Approach by phase

**Design (23–26 Nov).** The topic, the users and the first architecture came from the group's discussions and from ideation chats in the Claude app, which helped us turn catalogue topic 3 into a project definition (now `docs/PROJECT_DEFINITION.md`), the EDT1 canvas and the two diagrams. Before coding the data layer, Giovani wrote with the Claude app a phased work plan and the rules for the coding assistant (`CLAUDE.md`: scope discipline, code style, data integrity, a stop after every phase), so that the work would stay small, checkable and explainable at the soutenance. Abdelbasset contributed to the EDT1 project canvas and README structure during the initial design phase (23–26 Nov).

**Code.** All of Giovani's code was written with Claude Code, one phase at a time, in a fixed loop: a short plan, the implementation, the checks (tests, ruff, real runs), a report, then a stop until Giovani agreed or asked for changes. Each phase ended with its own commits and pull request.

- *Data layer (26–27 Nov):* the PDF reader, the fault table checked against the manual, the synthetic history, the hybrid index and the seven contract functions, with tests ([PRs #1–#8](https://github.com/Giovanipt2/Industrial-Maintenance-Assistant/pulls?q=is%3Apr+is%3Aclosed)).
- *Agent (first version, 26–29 Nov):* Abdelbasset built the LangGraph agent with Cline (NVIDIA Nemotron 120B): the `AgentState` schema, the 10 graph nodes (intake, diagnose_agent, diagnose_tools, planner, executor, validate, human_approval, create_work_order, handoff_to_expert, respond), conditional routing, agent prompts, tool integration and public API (`start_run`, `resume_run`, `get_result`). The first implementation used MCP and asynchronous execution; Abdelbasset later removed MCP, switched to synchronous nodes, and fixed blocking bugs and specification gaps through successive debugging rounds.
- *Agent review and rewrite (1–2 Dec):* after the agent was merged, Giovani, using Claude Code, compared it with the project definition, ran the demo with the real model, listed what did not work, and proposed a 5-step plan; Giovani approved the decisions and the agent was rebuilt step by step ([PRs #9–#14](https://github.com/Giovanipt2/Industrial-Maintenance-Assistant/pull/14)).
- *App and evaluation (2–3 Dec):* the Streamlit app, the scenario bank and the evaluation runner ([PRs #15–#18](https://github.com/Giovanipt2/Industrial-Maintenance-Assistant/pull/18)).

**Debugging.** Most problems were found by running the real models, not by unit tests: the merge that overwrote the data layer, the agent's crashes and silent errors, invented actions in the final answer, a supervisor comment ignored, and an "Ollama hang" that turned out to be the model writing whitespace inside a JSON answer. We asked Claude Code to reproduce each problem, explain the cause, and fix it in the smallest way we could explain.

**Evaluation.** Giovani asked for a broad bank of scenarios with expected behaviour before building the demo, so that it would also serve as the evaluation of §7. Claude Code drafted the scenarios, the gold answers (computed with pandas, never with the tools under test), the scoring and the RAGAS judge; Giovani checked every scenario before marking it as verified, and decided what to do with each failure.

**Writing.** Reports and explanations came from Claude Code during the work, and they were reviewed by the group members. The README, the project definition, the data-layer guide and this declaration were drafted by Claude Code from the logs and the EDT1 brief, then reviewed and corrected by Giovani. Abdelbasset contributed to the initial README and EDT1 project canvas during the writing phase.


**Slides.** Yanis first defined the content and the sections of the slides, and checked that the whole project was well covered by them. Only then, in order to save time on the formatting of the slides, Yanis used Claude Code (Claude Opus 5.5) to produce a PowerPoint file with that structure and the graph figures, imported into Canva: the AI handled the form, not the content.

**Self-understanding Slides (7 Dec).** Dhruv prepared self-understanding slides to support understanding and presentation preparation, and a group member used the Copilot SDK in VS Code to draft an Overleaf Beamer presentation from the project documentation just for self-understanding, diagrams, and evaluation results. The requested direction was an intuitive problem-to-solution story, a staged walkthrough of the agent graph, and a node-by-node GEN-03 example, without organizing the slides around course notebook numbers.

Abdelbasset did not use AI tools for the presentation slides; slide content and structure were defined manually by the group members.


## 3. Key prompts

The prompts were written in Portuguese; they are translated and shortened here. The full texts are in the work-plan prompt and in the appendix.

1. **Work plan of the data layer (26 Nov, Claude Code).** *"Read the CLAUDE.md and docs/ai_usage/prompt_data_layer.md. Run Phase 0 and stop at the end of it."* The plan (written beforehand with the Claude app) described nine phases, the facts of the manual, the files to produce and the checks of each phase; the same morning we told it: *"Delete everything you had done: we are NOT going ahead with MCP."* — **Answer:** the data layer, phase by phase, each with tests, a report and a stop; the MCP servers were removed from the plan.

2. **Symptom matching (26 Nov).** *"How does match_symptom work? What exactly was the problem in the demo case? Did you test that fixing it does not break other cases? Is it defensible to use only the title, or is it just an adaptation to our case that may not generalise? What is this threshold and why 0.55?"*, then: *"match_symptom stays the first layer, bringing the top 3 (100 % coverage); then the model picks one of the 3 using both the rank and the original sentence, so the decision comes from two places."* — **Answer:** a wider calibration (43 sentences in the manual, 10 out: the right malfunction always in the top 3), the 0.55 threshold justified, and the two-layer intake: embeddings propose 3 candidates, the LLM picks one or none.

3. **Symptom texts of the synthetic history (26 Nov).** *"We will not include qwen in the generation of the symptoms. Remove it from the code, I want you to do it: the rewrite with it will not work well. Write the symptom texts by hand; we only need to do it once and the data is synthetic anyway. I will review it after it is done."* — **Answer:** 88 hand-written technician sentences (observed symptom and context, never the cause), and a generator that reproduces the same files byte for byte.

4. **Open incidents (26 Nov).** *"Explain how the functions and queries work, and what these open_incidents are and how they differ from the other incidents."* — **Answer:** the explanation that GEN-03's unresolved fan-belt incident was invisible when the agent filtered the history by the overheating symptom; we chose to add `open_incidents` to `asset_stats` (contract addition).

5. **Recovering from the agent merge (1 Dec).** *"Switch to main, pull everything, and then we review everything that was done and planned, taking great care with conflicts."*, then: *"From his part we keep only the agent code; everything else must be ours, restoring what we had done, protecting the data, fixing the errors and cleaning what is useless."* — **Answer:** the checked data files and the single package layout restored from the last reviewed commit, the agent code kept, 103 tests passing again ([PR #9](https://github.com/Giovanipt2/Industrial-Maintenance-Assistant/pull/9)).

6. **Gap analysis and plan for the agent (1 Dec).** *"Make a detailed plan that considers where we were after Phase 8: review the contract, how far we were from fulfilling it, checking for possible weaknesses we had not mapped, all in one well-structured plan."* — **Answer:** a requirement-by-requirement gap table and a 5-step plan; the decisions included work orders as Markdown plus a runtime table, a planner whose steps are built in code, one LLM call in intake, a question route, a priority rule, and the model's built-in reasoning always off, so that the quality we measure comes from our system.

7. **Faithful final answer (1 Dec).** *"Option A [the plan written in code] is the main alternative, mixed with a better, more structured prompt, maybe with a few-shot strategy. I also want you to bring me your recommendations. I just don't want A to limit the model's answer too much."* — **Answer:** experiments on both models showing invented actions in 5 of 5 final answers; `answers.py` writes the work order and the plan in code, the LLM writes only a short opening from structured facts with one few-shot example; then 0 of 6 answers added an action.

8. **A scenario campaign before the demo (1 Dec).** *"When the system is complete and only the demo is left, we must run many tests to know how our model reacts, testing different scenarios and checking that the behaviour is the expected one; it is an evaluation metric, a bank of answers."* — **Answer:** the scenario bank of `eval/scenarios.jsonl` (26 evaluation cases with gold answers), the scoring of §7 on both models, and RAGAS faithfulness ([PR #18](https://github.com/Giovanipt2/Industrial-Maintenance-Assistant/pull/18)).

9. **The live demo (2 Dec).** *"The demo is live and lasts 5 minutes: at least one more diagnosis, two hand-offs (one completely absurd, one close to our problem, to show the agent knows when it must not act), and one question. Every case should be tested about 3 times on qwen 27B."* — **Answer:** six demo cases, each run 3 times on `qwen3.8:27b` (3/3 for all of them), and the plan of the remaining phases.

10. **Not a black box (2 Dec).** *"In the demo it will look like a black box: I send a request and I get an answer, but we don't see what happens underneath, for example the plan changing from 5-2-1 to 2-5. I was thinking we could include an animated graph (kept simple) that shows the agent’s current location while maintaining a simplified trace of its reasoning process, allowing us to demonstrate each step in action. How can we make this happen??"* — **Answer:** a live timeline (one sentence per node), the plan before and after the supervisor's comment, and the agent graph with the visited nodes coloured ([PR #16](https://github.com/Giovanipt2/Industrial-Maintenance-Assistant/pull/16)).

## 4. Kept, changed or rejected

| AI proposal or output | What we did | How we checked it |
|---|---|---|
| MCP servers for the tools (first plan) | **Rejected** by the group: direct imports are simpler and enough (considering the time we had to do the project)| — |
| Embedding each malfunction as title + test texts | **Changed** to the title alone | Calibration: 8/10 vs 7/10 and a wider gap to out-of-manual sentences; then 43 sentences, top-3 43/43 |
| One malfunction chosen by embeddings alone | **Changed** to top-3 candidates + the intake LLM picks one or none | Calibration errors were all inside the top 3; the code rejects any id outside the candidates |
| Symptom texts rewritten by `qwen3.8:27b` | **Rejected** (repeated invented readings, not reproducible); texts written once by hand | Reading the outputs; the generator reproduces the same CSV and database byte for byte |
| The plan's per-machine counts (~102 correctives) vs its total (~150) | **Changed** after the validation step caught the contradiction (GEN-05 MTBF check failed) | 19 validation checks of the generator |
| Fault table drafted by a parser | **Kept**, with causes and levels reviewed by Giovani | Line-by-line comparison with PNG renders of the manual's pages 71–81 |
| `open_incidents` and `pages` added to the contracts | **Kept** (contract additions) | Tests with values computed independently from the CSV; hit@3 by page 50 % → 83 % |
| The first agent (merged 28–29 Nov) | **Mostly rejected**: it had overwritten the checked data; its agent code was kept, then rewritten | 48 failing tests after the merge; a real demo run that crashed; 192 tests and real runs after the rewrite |
| Final answer written entirely by the LLM | **Changed**: plan and work order written in code, the LLM writes only the opening | Experiments: invented actions in 5/5 answers before, 0/6 after |
| Evidence filter on the final answer (option B) | **Rejected** by Giovani as unnecessary | — |
| Planner notes as a list of objects | **Changed** to a dict: the model wrote whitespace until its context was full ("Ollama hang") | Reproduced in isolation (4/4 runs ended normally after the change); a 1,024-token cap on every call |
| Repeated-action signal saying the action "did not remove the root cause" | **Changed** to facts only, with the rule in the prompt | GEN-05's most frequent cause went from last to first; the demo case unchanged |
| Lowering the symptom threshold to 0.53 for one sentence | **Rejected** by Giovani: a safe hand-off is acceptable | Calibration table: 0.53 would let 3 of 10 out-of-manual sentences through the first layer |
| Reusing the prompt cache to save ~10 s per diagnosis | **Postponed**: risk of a tool call instead of JSON | Measured on the Ollama log, not implemented |
| Demo comment "check stock first" (first plan) | **Changed** to "Do the coolant check first, the operator can do it now." | The new comment reordered the plan in every run (3/3 in the demo validation) |
| App layout, graph and tables | **Changed** after Giovani tested the app in the browser (graph size, labels, wrapping tables, reject button, comment cleared after use) | Screenshots, AppTest with the real model, the running app |
| RAGAS contexts limited to tool results | **Changed** to include the facts the code gives the final answer | Faithful openings scored 0.1–0.5 before; mean 0.61 → 0.92 after |
| Every scenario and gold answer of the evaluation | **Kept** after Giovani checked each one (`verified: true`) | Tests check every gold answer against the fault table and the history facts |
| Task-specific evaluation metrics | **Kept as separate measures**, rather than collapsed into one score: retrieval, diagnosis ranking, exact history answers, manual citations, tool choice, hand-offs, approval compliance, and faithfulness measure different behaviours | `eval/scoring.py` and `eval/results/report.md` report each metric with its denominator; tests check diagnosis gold steps against the fault table and history answers against independently computed facts. The results describe this small, synthetic test set, not expected performance on a real fleet |

## 5. Original contributions

What the group designed or decided, and where it is:

- **Problem, users and scope:** a technician and a supervisor on a fleet of six MEP-803A generators, one public-domain manual, synthetic history, local models only — the EDT1 canvas ([README appendix](README.md#appendix-edt1-project-canvas), first versions by Abdelbasset and Giovani on 23 Nov).
- **Architecture choices:** a single LangGraph agent of 10 nodes; ReAct for the diagnosis and Plan-and-Execute for the intervention; human approval only before the one write action; a safe hand-off instead of guessing; a question route; *the LLM proposes, the code decides* (causes, levels, plan steps, stock, warnings and the work order come from code) — [`agent/graph.py`](src/industrial_maintenance_assistant/agent/graph.py), [`agent/nodes.py`](src/industrial_maintenance_assistant/agent/nodes.py), [project definition §5](docs/PROJECT_DEFINITION.md#5-architecture).
- **Design decisions taken by Giovani during the work:** the two-layer symptom matching and its 0.55 threshold; hand-written symptom texts; `open_incidents`; restoring the data layer and keeping only the agent code; built-in reasoning off; the priority rule (open incident or MTBF under 30 days); the plan and work order written in code; the demo cases and comment; the live view of the agent in the app; keeping the threshold and postponing the cache optimisation — logged in the [appendix](#appendix-full-log).
- **Data:** the fleet, the stock values, the planted patterns of the history (GEN-03's fan belt, GEN-05's low MTBF, GEN-01's linked symptoms, the new GEN-06, winter failures, antifreeze out of stock) — [`data/processed/`](data/processed/), [`scripts/generate_incidents.py`](scripts/generate_incidents.py).
- **Tools and contracts:** the seven functions, their signatures and their rules for the LLM (JSON-safe output, the docstring as the tool description, errors as messages) — [`data_tools/tools.py`](src/industrial_maintenance_assistant/data_tools/tools.py), [`knowledge/search.py`](src/industrial_maintenance_assistant/knowledge/search.py).
- **The agent's prompts:** their wording was drafted with Claude Code; their rules came from our decisions and from what the real-model runs showed (the supervisor's comment takes precedence, notes only restate facts, the final answer never adds an action, how to weigh the history) — [`agent/prompts.py`](src/industrial_maintenance_assistant/agent/prompts.py).
- **Test sets:** the retrieval gold set, the history facts, the 53 calibration sentences and the 26 evaluation scenarios, all checked by Giovani — [`data/eval/`](data/eval/), [`eval/scenarios.jsonl`](eval/scenarios.jsonl).
- **Analysis of results:** which failures to accept (S6, a safe hand-off), which to explain (E02, a plausible alternative cause), which model runs the demo, and the reading of the faithfulness metric — [`eval/results/report.md`](eval/results/report.md), [README §7 and §12](README.md#7-evaluation-and-results).
- **Presentation Slides:** Dhruv and Yanis made Presentation Slides, which cover all the important ideas used by our agent , the core-architecture is nicely explained in a sequential manner. It also covers some walkthrough examples to show how our agent will work in different senarios.   
- **Abdelbasset's original contributions:** EDT1 project canvas and README structure (23 Nov); design, integration and progressive validation of the LangGraph agent orchestration (26 Nov–1 Dec); package restructuring; LangGraph Studio compatibility fixes.

## 6. Individual contributions

The Git history has two authors for Giovani ("Giovani" and "Giovani Mambrim Leme", 84 commits in total) and one for Abdelbasset ("El Hamrit", 30 commits).

**Giovani Mambrim Leme.** I took roles 1 and 2 from the start, so the manual, the RAG and all the structured data were mine, and from 1 December I also took over the rest: I reviewed and rebuilt the agent, then made the evaluation, the Streamlit app and the demo, while the others prepared the presentation. I used Claude Code for almost all of the code, but never as "write it and I'll trust it". We worked one phase at a time: it proposed a plan, implemented, ran the tests and gave me a report, and I only moved on after I understood what had been done and why. Whenever something was not clear to me (how the hybrid search really worked, what `open_incidents` were, what the latency gain would actually change) I stopped and asked for an explanation before deciding anything, because all decisions were made based on reasoning supported by evidence and concrete findings regarding functionality and performance. The decisions that shaped the project were mine: the two-layer symptom matching, writing the symptom texts by hand instead of generating them with qwen, keeping the model's own reasoning off so that what we measure comes from our system, writing the plan and the work order in code, keeping the 0.55 threshold, and choosing the demo cases. When the first version of the agent was merged and overwrote the data we had checked, I decided to restore our data layer and keep only the agent code, and then we went through the agent step by step with real runs of both models, which is where most of the real problems showed up. I also tested the app myself in the browser and kept asking for changes until it was readable on a projector and did not look like a black box. Finally, I checked every evaluation scenario and gold answer before marking them as verified.

**Abdelbasset El Hamrit.** I mainly took responsibility for Person 3 (agent orchestration), while also contributing to the initial data-layer tools (Person 2). I used Cline with NVIDIA Nemotron 120B as a coding assistant to help implement the data tools and build the LangGraph agent, including its 10 nodes, state schema, prompts, conditional routing and public API. I also used it during several debugging and review rounds to identify and correct architecture problems, specification gaps and execution errors. I did not simply retain the initial generated implementation: I rejected the MCP approach, moved from asynchronous to synchronous execution, improved symptom matching using embeddings and caching, adapted the data-layer contracts, and refined the planner and final response to keep operational decisions controlled by code. I also contributed to the initial README and EDT1 project canvas, restructured the package and fixed LangGraph Studio compatibility. The implementation was progressively checked through tests, code inspection and real execution.

**Yanis Blot--El Mazouzi.** For the presentation, I first defined the content and the sections of the slides myself, and took time to check that the whole project was well covered by my slide sections. Only then, in order to save time on the formatting of the slides, I used Claude Code to produce a PowerPoint file with that structure and the graph figures, which I imported into Canva: the AI handled the form, not the content.


**Dhruv Gupta.** First in the start of the project, I thought about various evaluation metrics for our agent, and also worked on the architecture structure of our Agent. Built some slides 'self-understanding-presentation' ,just for helping ourselves for presentation. Apart from this helped in making the presentation, and taking vital design decisions. I have used Gemini AI (free version!!!) time to time, for understanding and cross-validation puposes.  


---

## Appendix: full log

The entries below were written at the end of each phase, as the work went, and are consolidated here unchanged except for three things: the area in each title, "the user" replaced by Giovani, and the line on what Giovani checked, which was left as a to-do in the working files. Every entry names the tool, what was asked, what the AI produced, and what Giovani decided or checked.

### 2026-11-26 — Data layer: Phase 0: Repository setup

- Tool: Claude Code (Claude Opus 5.5)
- Asked for: a reproducible `uv` environment, central configuration and the folder skeleton of the data layer.
- AI produced: `pyproject.toml` (description, runtime/dev/eval dependencies, ruff and pytest settings), `uv.lock`, `.gitignore` additions, `.env.example`, `config.py` (paths, models, `AS_OF_DATE`, retrieval settings, thresholds), `knowledge/` and `data_tools/` packages, `tests/conftest.py` (skips `ollama` tests when the server is down), this log; moved `docs/AI_Usage.md` to `AI_USAGE.md`. A first attempt that included the MCP libraries was reverted after the group dropped MCP.
- Checked by Giovani: read the report and the checks of the phase, and approved it before the next one.

### 2026-11-26 — Data layer: Phase 1: Contracts and stubs

- Tool: Claude Code (Claude Opus 5.5)
- Asked for: the final signatures, return types and docstrings of the 8 contract functions, with stubs, so that Person 3 can build the agent against them today.
- AI produced: `knowledge/search.py` (`ManualChunk`, `search_manual` stub with two passages copied from PDF pages 77 and 105, real `render_page`), `data_tools/tools.py` (`Asset`, `FaultStep`, `Incident`, `LastIntervention`, `AssetStats`, `PartAvailability`; stubs of the 6 data functions, `lookup_fault_table(11)` returning the 5 real steps of page 77), `tests/data_tools/test_contracts.py` (exact keys, exact types, strict JSON). Checked that the functions wrap as LangChain tools and found that `ToolNode` needs `handle_tool_errors=True` for `ValueError` to reach the LLM.
- Checked by Giovani: read the report and the checks of the phase, and approved it before the next one.

### 2026-11-26 — Data layer: Phase 2: Reading and cleaning the PDF

- Tool: Claude Code (Claude Opus 5.5)
- Asked for: a reader that extracts the work-package pages of the manual, removes page furniture and joins hyphenated words, plus the WP titles.
- AI produced: `knowledge/pdf_reader.py` (`PageText`, `read_manual`, `clean_page_text` with `OCR_FIXES`, `wp_titles`), `tests/knowledge/test_pdf_reader.py` (8 tests). Measured the noise on the real PDF first (WP 0007 border extracted as runs of "F", 175 line-end hyphenations, 3 manual typos) and chose PyMuPDF's default text mode over `sort=True` (the latter puts two columns on one line on 46 of 88 pages).
- Decided by Giovani: also join upper-case words broken at a line end ("CUR-|RENT"), fix a fourth manual typo ("operate and mainte the"), and keep the two contract details proposed in Phase 1 (`failures_by_symptom` keyed by symptom text, `last_intervention.symptom` None for preventive records).
- Checked by Giovani: read the report and the checks of the phase, and approved it before the next one.

### 2026-11-26 — Data layer: Phase 3: Fault table and catalogues

- Tool: Claude Code (Claude Opus 5.5)
- Asked for: a parser that drafts the fault table from WP 0009, a line-by-line check against the rendered pages, the hand-written cause/action/parts columns, and the fleet and inventory files.
- AI produced: `scripts/draft_fault_table.py` (state machine over WP 0009, systems from the WP 0008 index), `data/processed/faults.csv` (51 steps, 19 symptoms), `assets.csv` (6 machines), `inventory.csv` (9 items, NSN from WP 0022), `tests/data_tools/test_data_files.py` (9 tests). Compared the draft with PNG renders of pages 71–81: no text correction was needed. Wrote `cause`, `action_taken` and `parts` for every step and set `level` to operator on 5 steps where the named cause is fixed by the operator and the next level is only the fallback.
- Decided by Giovani: reviewed the cause table and kept it; kept the 5 `level` changes (2.3, 9.3, 11.1, 18.3, 19.2); kept the implied actions of 7.2 and 18.2; steps 1.2 and 10.2 (diagnostic only) must never be drawn as the root cause of an incident in Phase 6; kept oil grade 15/40 for top-ups and the item names "Engine oil 10/15/40 (MIL-L-2104)" (the PDF prints "OEA HDO", the plan said "OE/HDO"); kept the fictitious fleet and stock values.
- Checked by Giovani: read the report and the checks of the phase, and approved it before the next one.

### 2026-11-26 — Data layer: Phase 4: Catalogue tools

- Tool: Claude Code (Claude Opus 5.5)
- Asked for: real `get_asset`, `match_symptom`, `lookup_fault_table` and `check_parts` over the Phase 3 files, cached loaders, a read-only connection to the incident log, and a calibrated similarity threshold.
- AI produced: `data_tools/store.py` (`load_faults`, `load_assets`, `load_inventory` with `lru_cache`; `connect_incidents` read-only, not cached because sqlite3 connections should not cross threads), the four functions in `data_tools/tools.py`, `tests/data_tools/test_catalog_tools.py` (19 tests, 4 need Ollama), embedding prefixes in `config.py`. Calibrated `match_symptom` on 12 hand-written technician sentences: embedding each malfunction as "title + test texts" (the plan) gave 7/10 and tied the demo case (overheating) with symptom 2; the title alone gave 8/10 with a wider gap to out-of-manual sentences (best in-manual ≥ 0.604, out-of-manual ≤ 0.500). Proposed threshold 0.55.
- Decided by Giovani: embed the title only (variant B); widen the calibration; accept "generator 3" and ordinals ("third generator") in `get_asset`; use numpy (added with `uv add`); add `parts` to `lookup_fault_table` (contract addition proposed by the AI after it found that the planner could not know inventory names).
- Wider calibration (43 in-manual sentences over the 19 symptoms, 10 out-of-manual): top-1 36/43, top-3 43/43; errors concentrated on symptoms 1 (read as 2), 4 (read as 3 or 13) and 6. Thresholds 0.54–0.59 all keep the 36 correct matches and reject 9/10 out-of-manual sentences; kept 0.55.
- Decided by Giovani after discussing three options (intake LLM picks among all 19; hand-written symptom descriptions, rejected for overfitting risk; top-k candidates): `match_symptom` returns the top-3 candidates (contract change) and the intake LLM picks one of them or none. The calibration set and a script to reproduce it were saved (`data/eval/symptom_match_calibration.jsonl`, `scripts/check_symptom_match.py`). README and Project_Definition updated (contracts §6.1, intake §5.1 and §6.4, failure handling §5.3).
- Checked by Giovani: read the report and the checks of the phase, and approved it before the next one.

### 2026-11-26 — Data layer: Phase 5: Knowledge base, index and search

- Tool: Claude Code (Claude Opus 5.5)
- Asked for: chunking of the manual, a hybrid index (ChromaDB + BM25), the real `search_manual` with Reciprocal Rank Fusion, a 12-question retrieval gold set and an acceptance test (target: hybrid hit@3 ≥ 80 %).
- AI produced: `knowledge/chunking.py` (19 troubleshooting chunks built from `faults.csv`; other WPs cut before each run of upper-case heading lines and packed into 250–600 words; 60 chunks in `data/processed/chunks.jsonl`), `knowledge/index.py` (Chroma with cosine distance and nomic-embed-text, BM25Okapi, code-preserving tokenizer, `rank_bm25`, `rank_vector`), the real `search_manual` (RRF, k = 60, 20 candidates per retriever), `scripts/build_index.py`, `scripts/check_retrieval.py`, `data/eval/retrieval_gold.jsonl` (12 questions written from the pages, `verified: false`), `tests/knowledge/test_chunking.py` and `test_search.py`, a `search_index` skip fixture. "Figure" chunks were dropped: no chunk starts with a caption, so the chunk type comes from the WP map only.
- Results on the gold set: hit@3 by WP — BM25 58 %, vector 75 %, hybrid 83 % (target met); MRR 0.490 / 0.632 / 0.696. hit@3 by page was only 50 % because `page` is where a chunk starts; after adding `pages` it is 58 / 75 / 83 %.
- Decided by Giovani: add `pages` (every page a chunk covers) to `search_manual` results (contract addition; troubleshooting spans read from the PDF text, since faults.csv only keeps each step's first page); keep RRF unweighted — code-only queries (NSN) rank low, but parts and NSN reach the agent through `lookup_fault_table` and `check_parts`; revisit if the evaluation shows retrieval misses on such queries.
- Checked by Giovani: read the report and the checks of the phase, and approved it before the next one.

### 2026-11-26 — Data layer: Phase 6: Synthetic incident log and SQLite database

- Tool: Claude Code (Claude Opus 5.5).
- Asked for: a seeded generator of the incident log with the planted patterns, a validation step, `incidents.csv` and `incidents.db`.
- AI produced: `data_tools/database.py` (`build_database`: typed table, two indexes, temporary file replaced at the end), `scripts/generate_incidents.py` (`--seed`, `--db-only`; quarterly PMCS, weighted symptoms with a winter factor, planted GEN-03 / GEN-01 / GEN-05 / GEN-06 patterns, `validate_log` with 19 checks), `data/processed/incidents.csv` and `incidents.db` (129 records: 88 corrective, 41 preventive), `data/processed/symptom_texts.csv` (the 88 technician sentences, written by the AI assistant: observed symptom and context only, never the cause), `tests/data_tools/test_incident_log.py` (10 tests). Found that the plan's per-machine table (~102 correctives) contradicted its total (~150) and made the GEN-05 MTBF check fail; the validation also caught that the planted incidents must count inside the per-machine totals.
- Decided by Giovani: ~15 correctives for GEN-01/02/03 (planted included), 6 for GEN-04, GEN-05 every 21 ± 5 days, 1 for GEN-06 (README and Project_Definition updated to ~130 records). The planned rewrite of symptom texts by the local LLM (qwen3.8:27b) was tried and dropped: its sentences repeated the same invented panel readings, sometimes added misleading observations, and were not reproducible even with a fixed seed. Giovani chose hand-written texts instead (done once; the whole log is now reproducible).
- Random draws never use steps 1.2 and 10.2 (Phase 3 decision), nor "Loose fan belt" for GEN-03 or symptoms 4 and 10 for GEN-01, so that the planted patterns stay clear.
- Results: all 19 validation checks pass; GEN-05 MTBF 20.3 days vs fleet median 45.6; symptoms 1, 2, 12 are 35 % of winter correctives vs 18 % the rest of the year; same seed → same CSV (texts included) and same database (identical SHA-256).
- Checked by Giovani: read the report and the checks of the phase, and approved it before the next one.

### 2026-11-26 — Data layer: Phase 7: History tools

- Tool: Claude Code (Claude Opus 5.5)
- Asked for: real `query_incidents` (parameterised SQL, newest first) and `asset_stats` (pandas over a look-back window ending at `AS_OF_DATE`) over `incidents.db`, with input validation and tests.
- AI produced: both functions in `data_tools/tools.py` (one fixed SQL text with NULL-safe optional filters, so user input never enters the SQL; `resolved` as bool; MTBF, MTTR, failures by symptom, last intervention, repeat-failure flag within `REPEAT_FAILURE_DAYS`); helpers `_known_asset` (same loose ids as `get_asset`, error listing the valid ids), `_parse_date`, `_history`; `tests/data_tools/test_history_tools.py` (16 tests, expected values computed from `incidents.csv`, independently of the tools).
- Found that the open fan-belt incident of GEN-03 (symptom 12) is invisible when the agent filters `query_incidents` by the overheating symptom and reads `asset_stats`; decided by Giovani: add `open_incidents` to `asset_stats` (contract addition, Project_Definition §6.1 and README updated).
- Results: GEN-03 over 180 days: 3 overheating events, repeat_failure true, one open incident (the fan belt); GEN-05 MTBF 20.2 days vs GEN-02 32.2 (365 days); GEN-06 MTBF None; 103 tests pass.
- Checked by Giovani: read the report and the checks of the phase, and approved it before the next one.

### 2026-11-26 — Data layer: Phase 8: Evaluation data and delivery

- Tool: Claude Code (Claude Opus 5.5)
- Asked for: exact answers about the history for the evaluation, final checks with the verified gold set, a one-page data-layer guide and the delivery pull request.
- AI produced: `scripts/export_history_facts.py` and `data/eval/history_facts.json` (13 facts computed with pandas directly from `incidents.csv`, `verified: false`, plus 5 planted patterns with their incident ids and the behaviour expected from the agent; a regenerated fact keeps its `verified` flag if its answer did not change), `docs/data_layer.md` (data files, setup and rebuild commands, how Person 3 uses the functions as tools, known limitations), links to it in README and Project_Definition.
- Checks: the 13 facts agree with `query_incidents` / `asset_stats` (two independent computations); retrieval with the verified gold set: hybrid hit@3 83 % (BM25 58 %, vector 75 %), MRR 0.696; symptom matching top-1 36/43, top-3 43/43; the generator and `--db-only` reproduce the committed CSV and database byte for byte; 103 tests pass; ruff clean.
- Checked by Giovani: read the report and the checks of the phase, and approved it before the next one.

### 2026-12-01 — Data layer: Restoring the data layer after the agent merge

- Tool: Claude Code (Claude Opus 5.5)
- Asked for: pull the agent work merged on `main` (20 commits, 28–29 Nov), review it against the plan and keep only the agent code; restore everything else to the reviewed data layer.
- AI found: the merge had replaced the checked data files (`faults.csv`, `incidents.csv`, `inventory.csv`, `assets.csv`, `incidents.db`) with earlier placeholder versions (invented troubleshooting steps, pages like "9-4"), replaced `data_tools/tools.py` and `generate_incidents.py`, moved `knowledge/` and `data_tools/` out of the package, removed `.gitignore` rules and committed generated files; 48 tests failed and 21 errored.
- AI produced: every non-agent file restored from the last reviewed commit (`a4ba576`), single package layout back (`industrial_maintenance_assistant.{knowledge,data_tools,agent}`), stray files removed (`all.txt`, `scripts/all.py`, `docs/AI_Usage.md`, flat `src/` modules); the agent code kept, with its imports pointed at the package and its config constants. 103 tests pass again; the agent graph compiles with its 10 nodes.
- Checked or changed by Giovani: chose the single package layout and to keep only the agent code from the merge.

### 2026-12-01 — Agent: Review and plan

- Tool: Claude Code (Claude Opus 5.5)
- Asked for: a review of the merged agent against Project_Definition §5–§7 and §12, and a detailed plan to fix it.
- AI produced: a code review and a real run of the demo scenario (qwen3.8:27b), which showed that the final node crashed with this model, `get_result` always failed, the work order was inserted into the read-only incident log with a broken query and the error hidden, the supervisor's rejection comment was ignored, the diagnosis ranked "top up the coolant" above the open fan-belt finding, and questions (history, manual) had no route. A 5-step plan (data-layer additions, infrastructure, nodes, end-to-end runs, documentation).
- Decided by Giovani: work orders as Markdown + a runtime table; planner built in code and ordered by the LLM; one LLM call in intake; safety warnings from the manual; a question route; metrics in `get_result`; priority rule "high if open incident or MTBF < 30 days"; `level` in fault steps; the model's built-in reasoning always off.
- Checked by Giovani: read the report and the checks of the phase, and approved it before the next one.

### 2026-12-01 — Data layer: Agent review, step 1: data-layer additions

- Tool: Claude Code (Claude Opus 5.5)
- Asked for: the data-layer additions of the agent review plan (approved by Giovani): who performs each fault step, the manual's safety warnings for the plan steps, and the agent's configuration constants.
- AI produced: `level` in `lookup_fault_table` steps (contract addition); `knowledge/search.py::manual_warnings(wp)` (WARNING / CAUTION blocks read from the chunks, without duplicates; a block ends at a heading, step number, figure caption or subtitle, and is cut after its last sentence that states a consequence with a modal verb, because in the PMCS tables the next cell runs on); `config.py`: `WORK_ORDERS_DB`, `PRIORITY_MTBF_DAYS`, `MAX_HYPOTHESES`, `TOOL_RESULT_MAX_CHARS`, `MAX_WARNINGS_PER_STEP`, `OLLAMA_NUM_CTX` 16384, `LLM_REASONING = False` (Giovani's decision: the model's built-in thinking stays off so that measured quality comes from our system); 4 tests; Project_Definition §6.1, §6.2 and update note 9.
- Checked by Giovani: read the report and the checks of the phase, and approved it before the next one.

### 2026-12-01 — Agent: Step 2: agent infrastructure

- Tool: Claude Code (Claude Opus 5.5)
- Asked for: the infrastructure of the plan: state, tools, work orders, graph routing, public API, with tests.
- AI produced: `state.py` (new fields intent, priority, estimated MTTR; reducers for evidence, tool_log, llm_calls, elapsed_s; the agent's MTTR was silently dropped before because the field was not declared), `tools.py` (the four contract functions wrapped with `tool()` so the LLM reads their own docstrings; `compact_result` trims long lists by item and keeps valid JSON instead of cutting at 3,000 characters), `work_orders.py` (priority rule, numbering after the highest WO id, Markdown document, row in `data/runtime/work_orders.db`; the incident log stays read-only), `graph.py` (routers moved here; question → respond, edit → executor, edited plan with errors → supervisor, rejected twice → handoff; `_timed` adds each node's run time), `api.py` (`get_result` fixed and extended with tool_calls, llm_calls, elapsed_s, priority; one `_stream` for start and resume; LangSmith metadata), minimal adaptations in `nodes.py`; 31 tests in `tests/agent/`. A real run checked the tool log, the evidence reducer, the timing and the work-order file and row.
- Checked by Giovani: read the report and the checks of the phase, and approved it before the next one.

### 2026-12-01 — Agent: Step 3: nodes and prompts

- Tool: Claude Code (Claude Opus 5.5)
- Asked for: the rewrite of the 10 nodes and their prompts following the plan, with tests that need no Ollama.
- AI produced: `prompts.py` (English prompts for intake, diagnosis, hypotheses, question answering, planner, final answer), `evidence.py` (evidence records per tool result; history signals computed in code: an open incident whose cause is a step of the symptom, and the same action repeated for the symptom; distinct sources), `nodes.py` rewritten (one structured intake call checked against the top-3 candidates and the asset list; ReAct diagnosis that counts tool calls and turns its conclusion into at most 3 hypotheses whose cause and level come from the fault table; planner whose steps are built in code and only ordered and annotated by the LLM; executor one step at a time with stock, who does it, manual warnings, MTTR and priority; validation of pages, parts and warnings; approval with approve/edit/reject/cancel; templates for hand-offs, cancellations and questions; one retry of an invalid structured answer). Tests: a scripted fake LLM in `tests/agent/conftest.py`, 29 node and evidence tests, 4 full runs through the public API. A test caught that the diagnosis under-counted its LLM calls; fixed. One real run of the demo with qwen3.8:27b (reasoning off) reached the work order in 70 s and 8 LLM calls, with the open fan-belt incident ranked first.
- Checked by Giovani: read the report and the checks of the phase, and approved it before the next one.

### 2026-12-01 — Agent: Step 3.1: faithful final answer and planner

- Tool: Claude Code (Claude Opus 5.5)
- Asked for: experiments with the real models on the supervisor's comments and on the final answer, then fixes for what they showed.
- AI produced: experiments on the saved demo state (4 supervisor comments × 2 runs, final answer × 3 runs, qwen3.8:27b and qwen2.5:7b). They showed that the planner's notes invented actions ("ready for immediate replacement", "use substitutes"), that the final answer repeated and extended them ("tighten the belt"; 5 of 5 answers had an invented action), that a comment asking for another order could be ignored, and that `done_by` said the next higher level did the whole step although the operator does the inspection. Changes: `answers.py` (new: the work order and the plan with the manual's exact wording, stock and warnings, written in code; hand-off, question and cancellation texts; a warning when a question was answered without any tool), `respond` (the LLM writes only the opening from structured facts, with rules and one few-shot example of another machine), `PLANNER_PROMPT` (the supervisor's comment takes precedence over the default order; notes only restate given facts), `DONE_BY` fixed. After the changes: 0 of 6 final answers added an action; "coolant first" and "skip the coolant step" were followed in 8 of 8 runs; an ambiguous "check the air intake before calling the next maintenance level" was not followed (0 of 4).
- Checked by Giovani: read the report and the checks of the phase, and approved it before the next one.

### 2026-12-02 — Agent: Step 4: end-to-end runs with the real models

- Tool: Claude Code (Claude Opus 5.5)
- Asked for: the test CLI of §10, end-to-end runs of the verification scenarios on qwen3.8:27b and qwen2.5:7b (reasoning off, one model per process), latency measured per call, at most 2 rounds of prompt tuning, and an Ollama test of the demo.
- AI produced: `scripts/run_agent_scenarios.py` (8 scenarios through the public API in a separate runtime folder: demo with the "coolant first" comment, out-of-manual symptom, history and manual questions, GEN-05 misfires, GEN-01 sudden stop, unknown machine, an "air intake first" comment; prints expected against observed, tool calls, LLM calls and the time of each node) and `tests/agent/test_demo_e2e.py` (`@pytest.mark.ollama`, structural checks of the demo). The runs found that the "Ollama hang" seen since step 3.1 was qwen3.8:27b writing whitespace inside a JSON answer until the context was full; the cause was the planner's notes schema (a list of objects), now a dict keyed by step number, and every call is capped at `LLM_MAX_TOKENS` = 1024. Other fixes: a leaked `</think>` draft removed from free-text answers; the repeated-action history signal now states facts only and the diagnosis prompt says how to weigh it (GEN-05 had ranked its most frequent cause last); shorter diagnosis summary; the hypotheses call carries the investigation's system prompt; the final answer keeps the plan's order; the statistics that answered a question are cited. Final runs: 6 of 8 scenarios on each model; the demo passed in every run on 27b (53–63 s) and passed its Ollama test on both models (27b 59.7 s, 7b 32.2 s). Not fixed, left to Giovani: "GEN-01 stopped suddenly under load" is handed off (similarity 0.53–0.54, under the 0.55 threshold) and "check the air intake (step 4) before the fan belt" is not followed by either model.
- Checked by Giovani: decided to keep the 0.55 threshold and to postpone the prompt-cache optimisation; checked the results before the next phase.

### 2026-12-02 — Evaluation, app and demo: Phase A: demo cases validated

- Tool: Claude Code (Claude Opus 5.5)
- Asked for: the scenario bank and one runner for the evaluation, starting with the cases of the 5-minute live demo, each run 3 times on qwen3.8:27b before it is chosen.
- AI produced: `eval/scenarios.jsonl` (13 scenarios, `verified: false`: 4 demo cases, 3 absurd and 3 near-domain hand-off candidates, the step 4 regression cases) and `eval/run_eval.py` (runs scenarios through the agent API with `--model`, `--tags`, `--ids` and `--repeat`, in a separate runtime folder; prints expected against observed and per-node times). It replaces `scripts/run_agent_scenarios.py`. Result on qwen3.8:27b, 3 runs each: the two diagnoses, the two questions, the three absurd requests and the access-door latch passed 3/3 (diagnoses 37–62 s, questions 4–14 s, hand-offs under 1 s). The trailer tyre and the peeling paint were handed off 3/3 but as "out of scope" instead of "symptom not in the manual"; their expectation was relaxed to the hand-off only.
- Checked by Giovani: chose the demo cases and the order of the live demo from the 3-run results.

### 2026-12-02 — Evaluation, app and demo: Phase B: Streamlit app with a live view of the agent

- Tool: Claude Code (Claude Opus 5.5)
- Asked for: a lean Streamlit app for the 5-minute live demo that does not look like a black box: one line per node while the agent runs, the plan before and after the supervisor's rejection, and the agent graph with the visited nodes coloured.
- AI produced: `app/run_view.py` (pure functions over the API's stream events: one sentence per node, the node that runs next, the plan and hypothesis tables, the Graphviz source of the graph drawn from the compiled graph's own edges) and `app/streamlit_app.py` (demo cases as sidebar buttons, chat input, live timeline in a status box, graph, approval panel with approve / reject with comment / cancel, before-and-after plans, result with the work-order file and the run's metrics; it imports only `agent/api.py`). The scripted-LLM fixtures moved to `tests/conftest.py` so the app tests share them; `pythonpath = ["app"]` added to the pytest settings. Tests: 4 run-view tests and 1 AppTest run of the demo diagnosis (reject, then approve), without Ollama. Checked with the real qwen3.8:27b through AppTest on the 6 demo cases in demo order: no exception, GEN-03 paused in 55 s, revised in 5 s and approved in 8 s (WO-0130); GEN-05 39 s + 6 s (WO-0131); questions 8 s and 14 s; hand-offs under 1 s.
- Checked by Giovani: tested the app in the browser on the demo diagnosis and asked for the fixes of Phase B.1.

### 2026-12-03 — Evaluation, app and demo: Phase B.1: app fixes after Giovani's test in the browser

- Tool: Claude Code (Claude Opus 5.5), with Streamlit's `developing-with-streamlit` skill
- Asked for: fixes after Giovani ran the demo diagnosis in the browser: a larger, readable graph using the free vertical space; the reject button not enabled while a comment is typed; table text cut in its cells; the status metric cut.
- AI produced: the graph is laid out as one vertical line for the main path of a diagnosis, with `diagnose_tools` and `handoff_to_expert` beside it and the edges that go back up kept out of the layout, drawn taller (`app/run_view.py`). The timeline scrolls in a fixed-height box that follows the newest line, next to the graph; the approval panel and the result now use the full width. The tables use `st.table`, which wraps text. The comment field updates on each key (`live=True`), and an empty comment is refused in the callback too. Work-order headings are shown smaller, and the buttons have fixed keys. `.streamlit/config.toml` serves the app on localhost only and hides the deploy menu; `.gitignore` ignores the local skill folders. Checked with the agent API (history question, absurd request) and with AppTest on the real qwen3.8:27b (demo diagnosis: paused in 50 s, revised in 5 s, approved in 6 s, WO-0130, no exception). 174 tests pass without Ollama. After a second test by Giovani: the graph is drawn at the shape of its box (`size` with `ratio=fill`), with larger text, in a wider column, and the hand-off node on the left of the main path; the comment field is emptied once the rejection is sent (a second click could have cancelled the plan); the panel below is emptied before the agent runs, so the page goes back up to the timeline and the graph.
- Checked by Giovani: tested the app again in the browser after each round (graph size and labels, tables, reject button, comment field) until it was readable on a projector.

### 2026-12-03 — Evaluation, app and demo: Phase C: full evaluation

- Tool: Claude Code (Claude Opus 5.5)
- Asked for: the evaluation of §7 (about 20 scenarios, all metrics, RAGAS faithfulness with a local judge), run on both models, with at most two rounds of fixes.
- AI produced: `eval/scenarios.jsonl` grown to 26 evaluation scenarios with gold answers (`verified: false`): 4 history-driven diagnoses (causes counted with pandas from `incidents.csv`), 8 diagnoses with a clue that points at one fault-table step, 4 history questions (facts H01, H05, H10, H11), 4 manual questions (retrieval gold), 4 hand-offs, 3 approval cases (reject then approve, the known S8 failure, a cancel). `eval/scoring.py` (checks and metrics, pure functions), `eval/report.py` (comparison table), `eval/run_eval.py` (runs, scores, retrieval hit@3, results JSON), `eval/faithfulness.py` (RAGAS faithfulness through Ollama's OpenAI endpoint, judge qwen3.8:27b, reasoning off), `tests/eval/test_scoring.py` (9 tests, including the gold answers checked against the fault table and the history facts). Round 1 found that the faithfulness contexts lacked the facts the code gives the final answer (request, hypotheses, plan), which made faithful openings score 0.1–0.5; the contexts now include them (27b mean 0.61 → 0.92). The judge's output cap was raised to 4096 tokens and a cut judgement is reported as not judged. The diagnosis prompt now says that an open incident counts only when its cause is a step of this fault table. Final results (`eval/results/report.md`): qwen3.8:27b 25/26 scenarios, top-1 93 %, top-3 100 %, history exact 100 %, manual WP 100 %, hand-offs 100 %, work orders only with approval 100 %, tools 100 %, faithfulness 0.92, diagnosis 43 s mean; qwen2.5:7b 23/26, top-1 93 %, history 75 %, manual WP 50 %, tools 92 %, faithfulness 0.84, diagnosis 22 s mean. Retrieval hit@3 83 % (both). Known failures: S8 on both models; E02 on 27b ranks battery connections above the repeated DEAD CRANK switch.
- Checked by Giovani: checked every scenario and gold answer and marked them verified; chose to keep E02 as a known limitation rather than spend a second round on it.

### 2026-12-03 — Evaluation, app and demo: Phase D: documentation and delivery

- Tool: Claude Code (Claude Opus 5.5)
- Asked for: a check of the project against the EDT1 brief (PDF in `project definition/`, git-ignored), then the final documentation: a professional README shaped by the brief, the project definition and the data-layer guide brought up to date, a review of the two diagrams, and a placeholder for the demo video (`demo_video/demo.mp4`).
- AI produced: a requirement-by-requirement check of the brief (all six minimum requirements met once LangSmith was configured; `AI_USAGE.md` still empty; the canvas lacked the repository URL); `LANGSMITH_ENDPOINT` read from the environment for EU accounts, with traces checked through the LangSmith API (every node, LLM call and tool call); `README.md` rewritten (problem and validation checks, the three routes with the demo case, course requirements with links, the seven architecture questions of the brief, nodes and tools, a data table with the brief's checklist, stack against the course defaults, evaluation results, observability, installation in five commands, usage, repository tree, limitations, the canvas as an appendix with updated fields); `docs/Project_Definition.md` updated (nodes, state, limits, API contract, conventions, evaluation results, task split, 5-minute demo, decisions); `docs/data_layer.md` (how the agent uses the functions, how to use the agent API); a diagram review (both match the compiled graph; optional improvements listed for Giovani). The five installation commands were run on a fresh clone without `.env`: environment, models, index and app in 13 s, a question answered, 183 tests passing.
- Checked by Giovani: reviewed the README and the documents, set the LangSmith key in his `.env`, recorded the demo video and published it (unlisted) on YouTube.

### 2026-12-04 — Evaluation, app and demo: Diagram adjustments

- Tool: Claude Code (Claude Opus 5.5)
- Asked for: the small adjustments listed in the phase D diagram review.
- AI produced: edits made directly on the two PNG files (no source file exists), with Pillow, matching font (Helvetica), size and colours measured on the images: the label `diagnose_agent → handoff_to_expert` now reads "no evidence / limit / invalid output"; in the system architecture, "Agent progress" reads "live timeline + agent graph", a caption under `planner` says its steps are built from `lookup_fault_table`, the executor caption names `asset_stats` (MTTR and priority), and the evaluation box describes `eval/` (26 scenarios, run_eval, RAGAS faithfulness with the 27b judge).
- Checked by Giovani: asked for these adjustments and approved the edited images.

### 2026-12-08 — Evaluation extended: hand-off precision, comments, stability, RAGAS

- Tool: Claude Code (Claude Opus 5.5)
- Asked for: the group was concerned about how far the agent could really be trusted and decided to add the metrics listed as missing: hand-off precision and recall (false hand-offs), supervisor-comment adherence, stability over repeated runs, and RAGAS answer relevancy, answer correctness, context precision and recall; both models run again, the documents updated, and an explanation of every metric for the presentation.
- AI produced: `eval/scoring.py` (`comment_followed`, `handoff_precision`, `stability`, `matching_scores`, false hand-off score); `eval/run_eval.py` (runs numbered, reference kept, the intake alone on the 53 calibration sentences); `eval/ragas_eval.py` replacing `faithfulness.py` (faithfulness, answer relevancy, answer correctness, and context precision/recall of the retriever on the retrieval gold set, judge `qwen3.8:27b`, embeddings `nomic-embed-text`); `eval/report.py` (agent table, retriever table, unsteady scenarios); 9 new scenarios (`verified: false`: 4 rejections with a comment, 5 manual questions from the retrieval gold set), 4 demo hand-off cases added to the evaluation, S6 relabelled as an in-manual case (a false hand-off); 4 tests. Both models run 3 times on the 39 scenarios (the 27B run was interrupted and its 64 finished runs rebuilt from the checkpoints). Results: `qwen3.8:27b` 95 % of runs pass, pass^3 92 %, hand-off recall 100 %, precision 88 %, comments followed 89 %, faithfulness 0.94, answer correctness 0.66, context recall 0.83. README §7 and §12, project definition §7 updated.
- Checked or changed by the user: Giovani
