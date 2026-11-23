# Industrial Maintenance Assistant

Project documentation for the industrial maintenance assistant agent.

## 1. Group name, members and private repository URL
**Group name:** (left blank)
**Members:** Giovani Mambrim Leme, Yanis Blot--El Mazouzi, Dhruv Gupta, Abdelbasset El Hamrit
**Private repository URL:** (left blank)

## 2. Topic (catalogue number or own topic)
**3 — Industrial maintenance assistant**

## 3. Target user
Field maintenance technicians in industrial plants who must diagnose an equipment failure and plan the corrective intervention quickly.

## 4. Problem and current pain
Technicians diagnose failures by manually searching equipment manuals (PDF) and scattered past-incident records, which is slow and error-prone. There is no single tool that retrieves relevant manual passages and similar past incidents, then proposes a structured intervention plan, so downtime is prolonged.

## 5. What the agent does, in 3 sentences
The agent receives a failure description from a technician and searches the equipment manuals and the synthetic incident log for relevant context. It reasons over the retrieved evidence to diagnose the probable root cause and proposes a step-by-step intervention plan. Before any work order is created, a human reviews and approves the plan.

## 6. Success criterion (metric and target)
**Metric:** Share of incidents resolved with the agent's proposed plan on first attempt (first-time fix rate), and average diagnosis time versus manual lookup.
**Target:** ≥ 80% first-time fix rate; at least 50% reduction in average diagnosis time.

## 7. Architecture: orchestration and agentic patterns
The system follows a **Plan-and-Execute** agentic pattern: a planner decomposes the technician's request into steps (retrieve manual context, search similar incidents, diagnose, draft plan) and an executor carries out each step through tools. **RAG** grounds the diagnosis in retrieved passages from PDF manuals and the CSV incident log. A **human-in-the-loop (HITL)** gate sits before the work-order action. Orchestration is handled by a central agent loop that alternates planning, tool execution, and reflection until the plan is complete.

## 8. Tools: name, input, output, one line each
| Name | Input | Output |
|------|-------|--------|
| manual_search | Query string + equipment ID | Relevant text passages from equipment manual PDFs |
| incident_lookup | Failure symptoms + equipment ID | Similar past incidents from the synthetic CSV log |
| diagnose | Retrieved manual passages + incident matches | Probable root cause and confidence |
| plan_intervention | Diagnosis + equipment context | Step-by-step intervention plan |
| create_work_order | Approved plan | Work order record (only after human approval) |

## 9. Data sources: access, size, licence, personal data
- **Equipment manuals (PDF):** Local read-only access; small corpus (tens of documents); vendor documentation licence for internal use; no personal data.
- **Synthetic incident log (CSV):** Local read-only access; small (hundreds of rows); synthetic data, internal licence; no personal data (synthetic, no real individuals).

## 10. Human approval point: which action, who approves
**Action:** Creation of the work order / start of the intervention.
**Who approves:** The maintenance technician or shift supervisor responsible for the equipment.

## 11. LLM and stack choices, with any change from the defaults
**LLM:** Default instruction-tuned model used for reasoning, RAG synthesis, and plan generation.
**Stack:** Python 3.12; RAG retrieval over PDF + CSV; Plan-and-Execute orchestration; HITL gate.
**Changes from defaults:** None — uses the stack defaults.

## 12. Top 3 risks and fallback plan
1. **Risk:** Retrieved manual passages are irrelevant or incomplete, leading to a wrong diagnosis. **Fallback:** Flag low-confidence diagnoses for human review; fall back to manual lookup by the technician.
2. **Risk:** The agent proposes an unsafe intervention. **Fallback:** The HITL gate blocks work-order creation until a supervisor reviews and edits the plan.
3. **Risk:** LLM hallucination of incident details from the CSV. **Fallback:** Ground all answers in retrieved sources with citations; require verification against the log before approval.

## 13. Demo scenario for December 9, in 3 steps
1. **Step 1:** The technician describes a failure (e.g., "pump overheating, error E12") to the agent.
2. **Step 2:** The agent retrieves the relevant pump manual section and similar past incidents, diagnoses the likely cause, and drafts an intervention plan.
3. **Step 3:** The technician or supervisor reviews and approves the plan; the agent creates the work order.
