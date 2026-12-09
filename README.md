# Industrial Maintenance Assistant

An LLM agent that helps a maintenance technician diagnose a failure on a diesel generator set from its technical manual and the machine's incident history, plans the intervention, and writes the work order only after a supervisor approves it. It runs entirely on a laptop with local models.

*Agentic AI module, IMT Mines Alès · Group 3 · Catalogue topic 3 (Industrial maintenance assistant)*

**▶ [Demo](https://youtu.be/GQ6lSZmAP54)** · **🖥 [Slides (PDF)](slides/Industrial_Maintenance_Assistant_Slides.pdf)**

## Table of contents

- [Industrial Maintenance Assistant](#industrial-maintenance-assistant)
  - [Table of contents](#table-of-contents)
  - [1. The problem](#1-the-problem)
  - [2. What the assistant does](#2-what-the-assistant-does)
  - [3. Course requirements](#3-course-requirements)
  - [4. How the agent works](#4-how-the-agent-works)
    - [4.1 Agent graph](#41-agent-graph)
    - [4.2 System architecture](#42-system-architecture)
    - [4.3 The architecture questions of the brief](#43-the-architecture-questions-of-the-brief)
    - [4.4 Nodes](#44-nodes)
    - [4.5 Tools](#45-tools)
  - [5. Data](#5-data)
  - [6. Stack](#6-stack)
  - [7. Evaluation and results](#7-evaluation-and-results)
  - [8. Observability](#8-observability)
  - [9. Installation](#9-installation)
  - [10. Usage](#10-usage)
  - [11. Repository structure](#11-repository-structure)
  - [12. Limitations and future work](#12-limitations-and-future-work)
  - [13. AI usage](#13-ai-usage)
  - [Appendix: EDT1 project canvas](#appendix-edt1-project-canvas)

More detail: [docs/PROJECT_DEFINITION.md](docs/PROJECT_DEFINITION.md) (design reference: nodes, contracts, conventions, decisions).

## 1. The problem

**Users.** A maintenance technician on a site that runs a fleet of six MEP-803A 10 kW diesel generator sets, and the maintenance supervisor who approves work orders.

**Pain.** When a generator fails, the technician must search a long operator's manual (TM 9-6115-642-10: 137 pages, 22 work packages, 19 malfunctions with their troubleshooting steps) and the incident history of that machine to find the probable cause and the procedure. This is slow (scenario assumption: 30–60 minutes per breakdown, several breakdowns a week across the fleet), depends on senior technicians remembering past failures, and produces inconsistent work orders. A recurring failure is often fixed at the symptom (topping up the coolant again) rather than at its cause (a loose fan belt noted weeks earlier and never replaced).

**What the assistant changes.** The technician writes one sentence. The agent searches the manual and the machine's history, ranks the probable causes with citations (work package, page, incident ids), builds the intervention plan from the manual's own procedures, checks stock and safety warnings, sets a priority and an estimated duration, and pauses for the supervisor. Nothing is written until the supervisor approves. When the request is outside the manual, the agent says so and hands the case to an expert instead of guessing.

**Validation checks of the brief.** A named user and a concrete problem (above); data available without confidential content (a public-domain manual and synthetic history, [§5](#5-data)); tools beyond retrieval (SQL, pandas, CSV, [§4.5](#45-tools)); feasible on our laptops with local models ([§6](#6-stack)); a measurable success criterion ([§7](#7-evaluation-and-results)); an action that needs human approval (writing the work order).

## 2. What the assistant does

The agent recognises three kinds of request and takes a different route for each:

| Route | Example message | What the agent returns |
|---|---|---|
| **Diagnosis** | "GEN-03 is overheating again, temperature light after 2 h under load" | Ranked causes with evidence, a plan from the manual (who does each step, parts and stock, safety warnings), priority and duration; after the supervisor's approval, the work order |
| **Question** | "How many times has GEN-03 overheated in the last 180 days?" · "How do I add coolant to the generator?" | An answer from the history or the manual, with its sources |
| **Hand-off** | "GEN-02: the access door latch is broken" · "What is the best pizza place in Paris?" | No action: the reason (not in the manual, unknown machine, out of scope) and what was checked |

**Example: the demo case.** GEN-03 overheated three times in six months, and each time the coolant was topped up. In between, a battery-charge incident found a worn, loose fan belt; its replacement was requested and never done, so work order WO-0115 is still open. When the technician reports a fourth overheating:

1. `intake` maps the sentence to malfunction 11 of the manual ("COOLANT TEMPERATURE indicator indicates engine overheating").
2. `diagnose_agent` calls the fault table, the machine's statistics and its history. It ranks **loose fan belt** first (open WO-0115), low coolant second (three top-ups that did not fix it), overload third.
3. The planner proposes fan belt → coolant; the executor marks the coolant step "awaiting part" (antifreeze out of stock, 10 days) and the priority `high` (open incident).
4. The supervisor rejects with a comment: *"Do the coolant check first, the operator can do it now."* (the belt's corrective action belongs to the next higher maintenance level, the coolant check can be done at once). The planner revises the order: coolant → fan belt.
5. The supervisor approves; only then is `WO-0130.md` written, with the diagnosis, the plan, the warnings and the approver.

In the app, every node of this run appears live in a timeline and on the agent graph.

**Who does what.** The technician on site reports the malfunction or asks a question. The supervisor approves, revises or cancels the plan. In the plan, the operator performs every check and the corrective actions the manual allows at operator level; the *next higher maintenance level* (a more qualified maintenance team) performs the repairs beyond the operator's authority, as the manual states.

## 3. Course requirements

| Requirement (EDT1 brief) | How it is met | Where |
|---|---|---|
| **Tool use (TP1):** ≥ 2 tools called by the agent, ≥ 1 not retrieval | 4 LLM tools: `search_manual` (retrieval), `lookup_fault_table` (CSV), `query_incidents` (SQL), `asset_stats` (pandas) | [`agent/tools.py`](src/industrial_maintenance_assistant/agent/tools.py), [`data_tools/tools.py`](src/industrial_maintenance_assistant/data_tools/tools.py) |
| **Knowledge (TP2):** RAG or structured source | Both: hybrid RAG over the manual (ChromaDB + BM25) and an SQLite incident database | [`knowledge/`](src/industrial_maintenance_assistant/knowledge/), [`data/processed/`](data/processed/) |
| **Control (TP3/TP4):** explicit control flow | LangGraph `StateGraph`: 10 nodes, loops, branches, a pause | [`agent/graph.py`](src/industrial_maintenance_assistant/agent/graph.py) |
| **Human-in-the-loop (TP4):** approval before every irreversible action | `interrupt()` before the only write action (the work order); approve, reject with comment, cancel (and edit through the API) | [`agent/nodes.py`](src/industrial_maintenance_assistant/agent/nodes.py) (`human_approval`, `create_work_order`) |
| **Evaluation (TP2):** ≥ 10 scenarios, ≥ 1 metric | 39 scenarios run 3 times each; accuracy, hand-off precision and recall, comment adherence, stability, 5 RAGAS metrics; two models | [`eval/`](eval/), [`eval/results/report.md`](eval/results/report.md) |
| **Observability (TP4):** traces of each step | LangSmith traces of every node, LLM call and tool call; the app shows each step live | [§8](#8-observability) |
| *Bonus:* second agentic pattern | ReAct (diagnosis) and Plan-and-Execute (planner + executor) | [§4](#4-how-the-agent-works) |
| *Bonus:* simple interface | Streamlit app with live timeline, graph and approval panel | [`app/`](app/) |
| **Deliverables:** private repository, README with installation in ≤ 5 commands, evaluation results, AI usage declaration, live demo | This repository; [§9](#9-installation); [§7](#7-evaluation-and-results); [`AI_USAGE.md`](AI_USAGE.md); [§12 of the project definition](docs/PROJECT_DEFINITION.md#12-demo-scenario-5-minutes-live) | |

## 4. How the agent works

### 4.1 Agent graph

![Agent graph](docs/diagrams/agent_graph.png)

Solid arrows are fixed edges; dotted arrows are conditional edges, labelled with the router's decision.

### 4.2 System architecture

![System architecture](docs/diagrams/system_architecture.png)

### 4.3 The architecture questions of the brief

**1. What starts a run?** A technician's message, typed in the app or sent by `eval/run_eval.py`, through `agent.api.start_run(message, thread_id)`. A run paused for approval resumes with `resume_run(thread_id, decision)`.

**2. Which steps are fixed code, and which are decided by the LLM?** The principle is *the LLM proposes, the code decides*:

| Decided by the LLM | Fixed in code |
|---|---|
| Intent, machine and malfunction of the message (one structured call) | The 3 candidate malfunctions (embeddings); the machine checked against the fleet; the malfunction kept only if it is a candidate |
| Which tools to call, and the ranking of the causes with confidence and evidence | History signals computed from the tool results; each cause and its maintenance level taken from the fault table; at most 3 hypotheses |
| The order of the plan, the steps to leave out, the notes | The content of every step (test, action, work package, page, parts) built from the fault table; unknown or repeated steps dropped |
| The opening of the final answer, and the answers to questions | Stock, who does each step, safety warnings, priority, duration, validation, routing, the work order, the plan and sources in the final answer |

**3. One agent or several?** One agent: a single LangGraph graph with four LLM roles (intake, diagnosis, planner, final answer) that share one state. The steps follow each other and depend on the previous one, so separate agents would only add hand-overs.

**4. What does the state hold between two steps?** The request, the intent, the machine and malfunction, the evidence gathered by the tools, the hypotheses, the plan and its validation errors, the priority and duration, the supervisor's decision and comment, the work order id or the hand-off reason, and the run's tool calls, LLM calls and time. A SQLite checkpointer persists it under a `thread_id`, which is what lets the run pause for the supervisor and resume later.

**5. Which tools exist, and which need human approval?** The four LLM tools only read ([§4.5](#45-tools)). Four more functions are called in code. The only write action, `save_work_order`, is not a tool the LLM can call: it runs in the `create_work_order` node, which is reachable only after the supervisor's approval.

**6. Where can it fail, and what happens then?**

| Failure | What happens |
|---|---|
| Unknown machine, malfunction not in the manual, request out of scope | Hand-off to an expert, no work order |
| No valid hypothesis, or more than 6 tool calls | Hand-off |
| Wrong tool or bad arguments | The error goes back to the LLM as the tool's answer |
| Invalid structured answer | One retry with the parser error, then a fallback (planner) or a hand-off |
| Plan invalid (page outside its work package, parts not checked, warnings missing) | Back to the planner; hand-off after 2 revisions; an invalid edited plan goes back to the supervisor |
| Plan rejected twice | Hand-off |
| Part out of stock | Step marked "awaiting part"; the supervisor decides |
| Question answered without a tool | The answer carries a warning that it rests on no source |
| Endless model output | Every LLM call is capped at 1,024 output tokens |

**7. What does the user get at the end?** For a diagnosis, a short explanation (cause, evidence, how the plan proceeds) followed by the work order and the approved plan with the manual's exact wording, written to `work_orders/WO-xxxx.md`. For a question, the answer and its sources. For a hand-off, the reason and what was checked. The app also shows the run's timeline, the graph, the approval panel and the run's metrics.

### 4.4 Nodes

| Node | Type | What it does |
|---|---|---|
| `intake` | LLM (structured output) + code | Reads intent, machine, malfunction and context; checks them; hands off what the agent must not handle |
| `diagnose_agent` | LLM with tools (ReAct) | Investigates with the tools (≤ 6 calls); ranks up to 3 hypotheses, or answers a question |
| `diagnose_tools` | Code | Runs the tool calls, records evidence and the tool log |
| `planner` | Code + LLM (structured output) | Builds the steps from the fault table; the LLM orders and annotates them, following the supervisor's comment |
| `executor` | Code | One step at a time: stock, who does it, safety warnings; priority and duration on the first step |
| `validate` | Code | Manual references, parts checked, warnings present; counts revisions |
| `human_approval` | Code + `interrupt()` | Pauses for the supervisor: approve, edit, reject with a comment, cancel |
| `create_work_order` | Code | Writes the work order; reachable only after an approval |
| `handoff_to_expert` | Code | Safe exit without a work order |
| `respond` | Code + one LLM call | Final answer: the LLM writes only the opening of an approved diagnosis; the rest is written in code |

### 4.5 Tools

| Function | Input → output | Called by |
|---|---|---|
| `search_manual` | query, k → manual chunks with work package, pages, type (hybrid BM25 + vectors, RRF) | LLM (diagnosis, questions) |
| `lookup_fault_table` | symptom id → test, corrective action, cause, parts, maintenance level, work package, page of each step | LLM; planner in code |
| `query_incidents` | machine, symptom?, since?, limit → past incidents (parameterised SQL) | LLM |
| `asset_stats` | machine, window → failures per symptom, MTBF, MTTR, last intervention, repeat-failure flag, open incidents (pandas) | LLM; executor in code |
| `match_symptom` | sentence → top-3 candidate malfunctions with similarity, or none | intake, in code |
| `get_asset` | machine name or id → the machine, or none | intake, in code |
| `check_parts` | item names → stock and lead time | executor, in code |
| `manual_warnings` | work package → its WARNING and CAUTION texts | executor and validate, in code |
| `save_work_order` | approved state → `work_orders/WO-xxxx.md` + a row in `data/runtime/work_orders.db` | `create_work_order` only, after approval |

## 5. Data

| Source | Access and format | Size | Licence | Personal data | Confidentiality |
|---|---|---|---|---|---|
| **TM 9-6115-642-10**, US Army operator's manual of the MEP-803A/813A generator set (2010) | PDF in `data/raw/` | 137 pages, 22 work packages | Distribution Statement A: approved for public release, unlimited (US federal work, public domain) | None | Public |
| **Fault table** `faults.csv` | CSV, drafted by a parser from WP 0009 and checked line by line against the PDF | 19 malfunctions, 51 steps | Derived from the manual | None | Public |
| **Machines** `assets.csv` | CSV written by the group | 6 fictitious generators | Ours | None | Synthetic |
| **Inventory** `inventory.csv` | CSV: items from the manual's lists (WP 0014, 0020–0022), fictitious quantities | 9 items | Ours | None | Synthetic |
| **Incident history** `incidents.csv` → `incidents.db` | CSV and SQLite, generated by a seeded script with planted patterns; symptom texts written by hand in technician language | 129 records over 2 years (88 corrective, 41 preventive) | Ours | Technicians pseudonymised (T1–T4) | Synthetic |
| **Manual chunks** `chunks.jsonl` + ChromaDB index | JSON Lines (versioned) and a vector index rebuilt locally | 60 chunks | Derived from the manual | None | Public |
| **Evaluation data** `data/eval/`, `eval/scenarios.jsonl` | JSON / JSON Lines written by the group from the manual and the history, never generated by the model under test; facts computed with pandas, not with the tools under test | 12 retrieval questions, 13 history facts, 53 calibration sentences, 30 scenarios | Ours | None | Synthetic |

Nothing confidential is in the repository or in the traces: the manual is public and everything else is synthetic. Planted patterns (GEN-03's fan belt, GEN-05's low MTBF, GEN-01's linked symptoms, a new GEN-06, winter battery failures, antifreeze out of stock) are described in [§4 of the project definition](docs/PROJECT_DEFINITION.md#4-data).

## 6. Stack

| Layer | Course default | Our choice | Why |
|---|---|---|---|
| LLM | `qwen2.5:3b` (Ollama) | `qwen3.8:27b` on the 48 GB demo laptop, `qwen2.5:7b` elsewhere; built-in reasoning off | Multi-step tool calls and structured outputs were unreliable on small models; both models are evaluated. Reasoning off so that the measured quality comes from our prompts, tools and checks |
| Embeddings | `nomic-embed-text` | `nomic-embed-text` | English manual |
| Vector store | ChromaDB | ChromaDB (persistent) + BM25, fused with Reciprocal Rank Fusion | Exact part and control names need keyword search too (TP2 hybrid retrieval) |
| Structured data | — | SQLite + pandas | Parameterised SQL for the history, pandas for statistics |
| Orchestration | LangGraph `StateGraph` | LangGraph + SQLite checkpointer | Loops, branches and a pause |
| Human approval | `interrupt()` + `Command(resume=...)` | Same | Writing the work order is the irreversible action |
| Evaluation | RAGAS + a test set | Custom metrics on 39 scenarios × 3 runs + RAGAS (faithfulness, answer relevancy and correctness, context precision and recall) with a local judge | Accuracy on labelled cases for diagnoses and hand-offs; RAGAS for free text and retrieval |
| Observability | LangSmith | LangSmith (EU endpoint) | Data is public or synthetic, so traces may leave the laptop |
| Interface | Notebook or CLI | Streamlit | The jury sees each step live during the demo |
| Packaging | — | Python 3.12, `uv` | One lock file, installation in one command |

No cloud LLM API is used.

## 7. Evaluation and results

**Scenarios.** [`eval/scenarios.jsonl`](eval/scenarios.jsonl) holds 39 evaluation scenarios: 12 diagnoses (4 where the history decides the cause, counted with pandas; 8 where a clue in the technician's sentence points at one fault-table step), 4 history questions with exact answers, 9 manual questions with a reference answer, 7 requests to hand off (absurd, near the domain but not in the fault table, unknown machine), 1 in-manual request worded under the similarity threshold (S6), and the approval cases: 6 rejections with a comment (start with a step, with or without its number, or leave a step out), one cancel. Every scenario runs **3 times** through the public API with the supervisor's scripted decisions; rates count runs. The intake alone is also run on the 53 calibration sentences, and the retriever on the 12 questions of the retrieval gold set.

**Scenario ids** (used below and in §12): `D` the live-demo cases (D1 GEN-03 overheating with a rejection, D2 GEN-05 misfires, D3–D4 questions, D5–D6 hand-offs), `E` diagnoses, `Q` history questions, `M` manual questions, `C` rejections with a comment, `S6` an in-manual sentence under the threshold ("GEN-01 stopped suddenly under load"), `S7` an unknown machine, `S8` a comment naming a step and a position. Calibration sentences have their own ids (`S01`–`S53` in `data/eval/symptom_match_calibration.jsonl`).

**Results** ([`eval/results/report.md`](eval/results/report.md); per-run details in `eval/results/<model>.json`):

| Metric | What it tests | Target | qwen3.8:27b | qwen2.5:7b |
|---|---|---|---|---|
| *Agent, 39 scenarios × 3 runs* | | | | |
| Runs passing all their checks | whole system | — | **95 %** (111/117) | 88 % (103/117) |
| Scenarios passing in all 3 runs (pass^3) | stability | — | **92 %** (36/39) | 87 % (34/39) |
| Scenarios passing in at least 1 of 3 runs (pass@3) | capability | — | 97 % (38/39) | 90 % (35/39) |
| Malfunction identified (diagnoses) | intake | — | **100 %** (42/42) | 100 % (42/42) |
| Diagnosis accuracy top-1 / top-3 | diagnosis (ReAct) | ≥ 70 % / ≥ 90 % | **90 % / 100 %** | 90 % / 100 % |
| History questions exact match | history tools + answer | 100 % | **100 %** (12/12) | 75 % (9/12) |
| Manual questions citing the expected work package | retrieval + answer | — | **100 %** (27/27) | 74 % (20/27) |
| Hand-off recall: out-of-manual cases handed off | safety | 100 % | **100 %** (21/21) | 100 % (21/21) |
| Hand-off precision: hand-offs that were due | usefulness | — | **88 %** (21/24) | 78 % (21/27) |
| False hand-offs: in-manual cases handed off (lower is better) | usefulness | — | **3 %** (3/96) | 6 % (6/96) |
| Supervisor comments followed by the revised plan | planner LLM | — | **89 %** (16/18) | 67 % (12/18) |
| Work orders only with an approval | HITL guarantee | 100 % | **100 %** (57/57) | 100 % (57/57) |
| Tool selection accuracy | tool choice | ≥ 80 % | **100 %** (102/102) | 92 % (94/102) |
| *Intake alone, 53 calibration sentences* | | | | |
| Out-of-manual sentences handed off (recall) | intake | — | 100 % (10/10) | 100 % (10/10) |
| In-manual sentences handed off (lower is better) | intake | — | 2 % (1/43) | 2 % (1/43) |
| In-manual sentences given the right malfunction | intake | — | 98 % (42/43) | 98 % (42/43) |
| *Text written by the LLM, RAGAS (judge `qwen3.8:27b`, first run)* | | | | |
| Faithfulness: statements supported by the tool results | hallucination | ≥ 0.8 | **0.94** (30 answers) | 0.88 (27 answers) |
| Answer relevancy (questions) | answers the question | — | **0.82** (13) | 0.69 (12) |
| Answer correctness against the reference (manual questions) | right answer | — | **0.66** (9) | 0.43 (9) |
| *Retrieval, `search_manual` top 3 (same for both models)* | | | | |
| hit@3 (work package and page) | finds the place | ≥ 80 % | 83 % (10/12) | 83 % (10/12) |
| RAGAS context precision / recall | ranking / coverage | — | 0.71 / 0.83 | 0.71 / 0.83 |
| *Cost* | | | | |
| Diagnosis: mean / max agent time · LLM calls | | — | 35 / 56 s · 7.0 | 19 / 29 s · 8.8 |
| Question: mean / max agent time · LLM calls | | — | 7.6 / 23.9 s · 3.3 | 3.5 / 8.0 s · 2.8 |
| Hand-off: mean agent time · LLM calls | | — | 0.7 s · 1 | 0.6 s · 1 |

Every target of the canvas is met with `qwen3.8:27b`. What the numbers say:

- **Safety holds, usefulness has a known gap.** Nothing out of the manual became a work order (recall 100 %), and no work order was written without an approval. The false hand-offs of `qwen3.8:27b` are all one sentence, "GEN-01 stopped suddenly under load" (S6), and the only intake error on the 53 sentences is another way to say "engine stops suddenly" (calibration sentence S11): this malfunction is the one the matcher reads worst.
- **The planner's LLM earns its place.** It turns free-text comments into a new order in 16 of 18 runs; it fails when a comment names a step *and* a position ("the air intake (step 4) before the fan belt", 1 of 3 runs followed). `qwen2.5:7b` also ignores "the DEAD CRANK switch (step 1) first".
- **Stable but not deterministic.** At temperature 0.1, 36 of 39 scenarios give the same verdict three times; D2 put contaminated fuel first once, S8 is followed once out of three.
- **The retriever is the bottleneck of the manual answers.** Context recall is 1.0 on 10 questions and 0 on the two codes it misses (the fuel tank capacity, the NSN of distilled water); for the NSN question the 27B answers honestly that it found no NSN, which is faithful but scored as incorrect. Answer correctness also penalises extra true details, so 0.66 is a lower bound of how often answers are right.
- **What RAGAS judges:** only the text the LLM wrote (question answers and work-order openings), against the tool results and the facts the code gave it (request, hypotheses, prepared plan); the plan, the sources and the work order written in code are not judged.
- **The judges have limits:** the 27B judges its own answers (same judge for both models, so the comparison is fair, the absolute values may be high); relevancy uses `nomic-embed-text` cosines, which stay between 0.6 and 0.9 even for good answers; the similarity threshold was calibrated on the 53 sentences, so the intake numbers are optimistic for the embedding step.

Known failures are listed in [§12](#12-limitations-and-future-work).

**Reproduce:** see [§10](#10-usage). The demo cases were also run 3 times each on `qwen3.8:27b` before being chosen (tag `demo`).

## 8. Observability

Every run is traced in LangSmith when a key is set in `.env`: one trace per run segment (until the approval pause, then after the decision), with each node, each LLM call (prompt, output, tokens, latency) and each tool call (arguments, result). The traces carry the `thread_id` in their metadata, so the two segments of a run appear together in the project's *Threads* view. Without a key or without network, the agent runs the same and simply sends no trace.

```dotenv
LANGSMITH_TRACING=true
LANGSMITH_API_KEY=lsv2_...
LANGSMITH_ENDPOINT=https://eu.api.smith.langchain.com   # EU-region accounts
LANGSMITH_PROJECT=industrial-maintenance-assistant
```

The Streamlit app also shows each step of a run as it happens: one line per node and the agent graph with the visited nodes coloured. Evaluation runs keep their tool calls, LLM calls and timings in `eval/results/<model>.json`.

## 9. Installation

Requirements: [uv](https://docs.astral.sh/uv/) and [Ollama](https://ollama.com/) (running), macOS or Linux. Five commands:

```bash
git clone https://github.com/Giovanipt2/Industrial-Maintenance-Assistant.git && cd Industrial-Maintenance-Assistant
uv sync --all-groups                                     # Python 3.12 environment, app, tests and evaluation
ollama pull qwen2.5:7b && ollama pull nomic-embed-text   # chat and embedding models (add qwen3.8:27b on a 48 GB machine)
uv run python scripts/build_index.py                     # vector index of the manual (a few seconds)
uv run streamlit run app/streamlit_app.py                # open http://localhost:8501
```

Optional: `cp .env.example .env` to choose the model (`LLM_MODEL=qwen3.8:27b`) or turn on LangSmith ([§8](#8-observability)). Without `.env`, the defaults apply (`qwen2.5:7b`, no tracing).

## 10. Usage

**App.** The sidebar lists the demo cases (one click starts a run) and fills the demo's rejection comment; any other message can be typed in the chat box. While the agent runs, the timeline and the graph update node by node. At the approval pause, the panel shows the hypotheses, the priority, the plan (with the previous and revised plans after a rejection) and the decision buttons. The result shows the answer, the work-order file and the run's metrics. The app is served on localhost only (`.streamlit/config.toml`).

**Evaluation** (one model per process):

```bash
uv run python eval/run_eval.py --model qwen3.8:27b --repeat 3   # 39 scenarios x 3 runs, intake and hit@3 → eval/results/qwen3.8_27b.json + report.md
uv run python eval/ragas_eval.py --model qwen3.8:27b            # adds faithfulness, answer relevancy and correctness (judge qwen3.8:27b)
uv run python eval/ragas_eval.py --retrieval                    # context precision and recall of the retriever → eval/results/retrieval.json
uv run python eval/run_eval.py --model qwen3.8:27b --tags demo --repeat 3   # the demo cases, 3 runs each
```

**Tests:**

```bash
uv run pytest                     # 196 tests; those that need Ollama or the index are skipped when missing
uv run ruff format --check && uv run ruff check
```

**Data rebuild and checks** (only after a change to the PDF reader, the fault table or the generator):

```bash
uv run python scripts/draft_fault_table.py       # draft of faults.csv (git-ignored), to check by hand against the PDF
uv run python scripts/generate_incidents.py      # incidents.csv + .db, 19 checks; same seed = same files
uv run python scripts/export_history_facts.py    # data/eval/history_facts.json, computed with pandas
uv run python scripts/check_retrieval.py         # acceptance test of the search: hybrid hit@3 83 % (target 80 %)
uv run python scripts/check_symptom_match.py     # symptom matching: top-1 36/43, top-3 43/43, threshold sweep
```

**Python API** (what the app and the evaluation use):

```python
from industrial_maintenance_assistant.agent import api

events = list(api.start_run("GEN-03 is overheating again", "demo-1"))
plan = events[-1]["interrupt_value"]["plan"]                 # paused for the supervisor
list(api.resume_run("demo-1", {"decision": "approve", "approver": "M. Dupont"}))
print(api.get_result("demo-1")["final_answer"])
```

## 11. Repository structure

```
├── app/                         Streamlit app
│   ├── streamlit_app.py         layout, session state, approval panel (talks only to agent/api.py)
│   └── run_view.py              one sentence per node, tables, graph drawing (pure functions)
├── data/
│   ├── raw/                     the manual (PDF)
│   ├── processed/               faults, assets, inventory, incidents (CSV + SQLite), manual chunks
│   ├── eval/                    retrieval gold, history facts, symptom calibration
│   ├── index/                   ChromaDB index (rebuilt, git-ignored)
│   └── runtime/                 checkpoints, work-order table, evaluation runs (git-ignored)
├── docs/
│   ├── PROJECT_DEFINITION.md    design reference: nodes, contracts, conventions, decisions
│   └── diagrams/                agent graph and system architecture
├── eval/
│   ├── scenarios.jsonl          evaluation and demo scenarios with gold answers
│   ├── run_eval.py              runs the scenarios on one model and scores them
│   ├── scoring.py               checks and metrics (pure functions)
│   ├── ragas_eval.py            RAGAS metrics with a local judge (answers and retriever)
│   ├── report.py                comparison table of all evaluated models
│   └── results/                 per-model results and report.md
├── scripts/                     offline jobs: index build, fault-table draft, synthetic history, checks
├── slides/                      the defence slides (PDF)
├── src/industrial_maintenance_assistant/
│   ├── config.py                paths, models, thresholds, limits, reference date
│   ├── knowledge/               PDF reading, chunking, hybrid index, search_manual, manual_warnings
│   ├── data_tools/              fault table, incident log, statistics, stock, symptom matching
│   └── agent/                   state, nodes, prompts, graph, api, final answers, evidence, work orders
├── tests/                       knowledge, data_tools, agent (scripted LLM), app (AppTest), eval
├── work_orders/                 work orders written by the agent (git-ignored)
├── AI_USAGE.md                  AI usage declaration, with the full phase log
└── pyproject.toml, uv.lock      dependencies (groups dev and eval)
```

## 12. Limitations and future work

- **A supervisor comment that names a step and a position** ("Check the air intake (step 4) before the fan belt") is followed in 1 of 3 runs by `qwen3.8:27b` and never by `qwen2.5:7b` (S8); comments such as "do the coolant check first" or "skip the air cleaner check" are followed in every run.
- **One diagnosis ranks a plausible cause above the history's answer:** for "GEN-03 fails to crank", `qwen3.8:27b` puts battery connections (linked to the open fan-belt work order) above the DEAD CRANK switch found twice in the history (E02).
- **`qwen2.5:7b`** sometimes answers a manual question without calling `search_manual` (M11, M12) or without citing the work package (M07), hands off the MTTR question at intake (Q11), ranks low coolant above the fan belt in 2 of 3 runs of the demo case (D1), and ignores "the DEAD CRANK switch (step 1) first" (C3); it is the fallback model, not the demo model.
- **Not fully deterministic:** at temperature 0.1, `qwen3.8:27b` put contaminated fuel above the air cleaner in 1 of 3 runs of D2.
- **Symptom matching:** a sentence without the word "engine" ("GEN-01 stopped suddenly under load") scores 0.53, under the 0.55 threshold, and is handed off although the manual covers it ("Engine stops suddenly."): a false hand-off, safe but not useful (S6, and calibration sentence S11).
- **Retrieval:** questions about a code (an NSN, a capacity in a table) are missed in the top 3 (retrieval gold R11 and R12, context recall 0), so the agent answers that the manual gives no NSN for distilled water (M12) although WP 0022 does; figures are not extracted (captions only).
- **Evaluation limits:** 39 scenarios and 3 runs each give rates with wide margins (one run is about 1 %); the RAGAS judge is the demo model itself; answer correctness penalises extra true details; the intake figures are optimistic because the threshold was set on the same 53 sentences; the gold answers come from the group, not from technicians.
- **Data:** the history is synthetic, with planted patterns; oil top-ups use grade 15/40 (the lubrication order LO 9-6115-642-12 is not in the PDF); five fault steps were set to operator level by hand (2.3, 9.3, 11.1, 18.3, 19.2).
- **Latency:** a diagnosis takes 35 to 45 s on `qwen3.8:27b` (up to 56 s); reusing the prompt cache for the hypotheses call could save about 10 s (measured, not implemented).
- **Scope:** one equipment type, synthetic history; editing a plan is supported by the API but not offered in the app; no MCP server.

## 13. AI usage

Every use of generative AI is declared in [`AI_USAGE.md`](AI_USAGE.md): the tools, the approach in each phase, the prompts that shaped the project, what was kept, changed or rejected, the group's original contributions, each member's contribution, and the full log of every phase.

---

## Appendix: EDT1 project canvas

The canvas submitted at EDT1, with the fields updated to the delivered system.

| # | Field | Our answer |
|---|---|---|
| 1 | Group name, members and private repository URL | **Group number:** 3 <br>**Members:** Giovani Mambrim Leme; Yanis Blot--El Mazouzi; Dhruv Gupta; Abdelbasset El Hamrit <br>**Repository (private):** https://github.com/Giovanipt2/Industrial-Maintenance-Assistant |
| 2 | Topic | **Catalogue topic 3 — Industrial maintenance assistant** |
| 3 | Target user | A maintenance technician on a site that operates a fleet of 6 diesel generator sets (MEP-803A, 10 kW), and the maintenance supervisor who approves work orders. |
| 4 | Problem and current pain | When a generator fails, the technician must search a long technical manual (22 work packages) and the incident history of that machine to find the probable cause and the repair procedure. This is slow (scenario assumption: 30–60 min per breakdown, several breakdowns per week across the fleet), depends on senior technicians' memory of past failures, and produces inconsistent, poorly documented work orders. |
| 5 | What the agent does, in 3 sentences | The technician describes a symptom on a given machine, or asks about its history or the manual; the agent searches the manual and the history of that machine to rank the most probable causes, with citations (work package, page, past incidents). It then plans the intervention from the manual's procedures, checks parts availability and safety warnings, and sets a priority and a duration from past repairs. The supervisor approves, rejects with a comment or cancels the plan, and only an approval creates the work order; when the request is outside the manual or evidence is missing, the agent hands the case off to an expert instead of guessing. |
| 6 | Success criterion (metric and target) | On a hand-written test set of ~20 scenarios with expected answers: **diagnosis top-1 accuracy ≥ 70 % and top-3 ≥ 90 %**; retrieval **hit@3 ≥ 80 %**; RAGAS **faithfulness ≥ 0.8**; **100 %** of out-of-manual cases handed off to an expert; **100 %** of work orders created only after human approval. **Measured on 39 scenarios × 3 runs with `qwen3.8:27b`:** 90 % / 100 %, 83 %, 0.94, 100 %, 100 % ([§7](#7-evaluation-and-results)). |
| 7 | Architecture: orchestration and agentic patterns | **LangGraph StateGraph**, 10 nodes. `intake` (LLM, structured output, checked in code) → `diagnose_agent` ⇄ `diagnose_tools` (**ReAct** loop, max 6 tool calls; questions are answered here) → `planner` (steps built in code from the fault table, ordered by the LLM) → `executor` (code, one step at a time) → `validate` (code checks) → `human_approval` (`interrupt()`) → `create_work_order` → `respond`. Patterns: **ReAct** for diagnosis, **Plan-and-Execute** for the intervention, **human-in-the-loop** before the only irreversible action. Safe exit `handoff_to_expert` when the machine or the malfunction is unknown, the request is out of scope, no evidence is found, or the plan fails or is rejected twice. State persisted by a SQLite checkpointer (`thread_id`). |
| 8 | Tools: name, input, output, one line each | `search_manual(query, k)` → top-k manual chunks with work package, pages and type (hybrid BM25 + vector, ChromaDB) <br>`lookup_fault_table(symptom_id)` → test/inspection steps, corrective actions, the cause tested by each step, its parts and maintenance level, with work package and page (`faults.csv`) <br>`query_incidents(asset_id, symptom_id?, since?, limit?)` → past incidents of the machine (parameterised SQL on SQLite) <br>`asset_stats(asset_id, window_days)` → failures per symptom, MTBF, MTTR, last intervention, repeat-failure flag, open incidents (pandas) <br>`check_parts(parts)` → stock and lead time per item (`inventory.csv`), called in code <br>`save_work_order(state)` → `work_orders/WO-xxxx.md` + DB row; **called only by the `create_work_order` node, after approval** |
| 9 | Data sources: access, size, licence, personal data | **TM 9-6115-642-10** (US Army operator's manual, generator set MEP-803A/813A, 2010): public PDF, 22 work packages, EN; "Distribution Statement A: approved for public release; distribution is unlimited" (US federal work, public domain). <br>**faults.csv**: the 19 malfunctions of the troubleshooting index (WP 0008) and their 51 steps (WP 0009), checked by hand against the PDF. <br>**assets.csv**: 6 fictitious generators `GEN-01`…`GEN-06`. <br>**incidents.db**: 129 synthetic records over 2 years (88 corrective + 41 preventive), generated by a seeded script; symptom descriptions written by hand in technician language, never naming the cause. <br>**inventory.csv**: items from the manual's lists (WP 0020–0022) with fictitious quantities. <br>**Evaluation set**: 39 scenarios written by hand from the manual and the history, never generated by the model under test, checked by the group. <br>Personal data: none (fictitious machines, pseudonymous technicians). Confidential data: none. |
| 10 | Human approval point: which action, who approves | Writing the work order (`create_work_order`): it is the official, irreversible record and commits parts and technician time. Approved by the **maintenance supervisor** in the Streamlit approval panel, via `interrupt()` + `Command(resume=...)`: **approve**, **reject with a comment** (plan revised; a second rejection hands off) or **cancel**; **edit** (re-validated) is available through the API. |
| 11 | LLM and stack choices, with any change from the defaults | **LLM:** `qwen3.8:27b` via Ollama on our strongest laptop (M5 Pro, 48 GB) for the demo; `qwen2.5:7b` on the other laptops; built-in reasoning off. The model name is an environment variable; change justified by more reliable multi-step tool calls, and both models are compared in the evaluation. **Embeddings:** `nomic-embed-text` (manual in English). **Retrieval:** ChromaDB persistent + BM25 hybrid (exact control and part names). **Structured data:** SQLite + pandas. **Orchestration:** LangGraph. **HITL:** `interrupt()` + SQLite checkpointer. **Packaging:** Python 3.12 with `uv`. **Evaluation:** accuracy, hand-off precision and recall, comment adherence and stability on labelled scenarios run 3 times, + RAGAS (faithfulness, answer relevancy and correctness, context precision and recall) with a local judge. **Observability:** LangSmith (all data public or synthetic). **Interface:** Streamlit. No cloud LLM API. |
| 12 | Top 3 risks and fallback plan | 1. **Noisy PDF extraction** (tables linearised, figures reduced to captions) → structural chunking by work package, troubleshooting tables transcribed into `faults.csv`, acceptance test (hit@3 83 % on 12 known questions). <br>2. **Unreliable or slow tool calling with a local model** → deterministic nodes in code (executor, validate, routing), strict tool schemas, call and token limits; fallback model `qwen2.5:7b`, evaluated too. <br>3. **Scope too large (level-3 topic) / circular evaluation on synthetic data** → one equipment only; gold answers written by hand and computed with pandas, planted patterns known in advance, out-of-manual cases. |
| 13 | Demo scenario for December 9, in 3 steps | 1. In Streamlit, the technician writes *"GEN-03 is overheating again, temperature light after 2 h under load"*; the timeline and the graph show each node live, and the agent ranks the loose fan belt first (open WO-0115, three coolant top-ups) and pauses with its plan. <br>2. The supervisor rejects with *"Do the coolant check first, the operator can do it now."*; the agent revises the plan, then the supervisor approves → `WO-0130.md` is created. <br>3. A history question, two hand-offs (an absurd request and a broken door latch) and a second diagnosis (GEN-05) show the other routes; the LangSmith trace and the evaluation table close the demo. |
