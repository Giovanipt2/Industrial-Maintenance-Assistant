# Industrial Maintenance Assistant

| Field | Your answer |
|-------|-------------|
| 1. Group name, members and private repository URL | **Group name:** (left blank)<br>**Members:** Giovani Mambrim Leme, Yanis Blot--El Mazouzi, Dhruv Gupta, Abdelbasset El Hamrit<br>**Private repository URL:** (left blank) |
| 2. Topic (catalogue number or own topic) | 3 — Industrial maintenance assistant |
| 3. Target user | Field maintenance technicians in industrial plants who diagnose equipment failures and plan interventions |
| 4. Problem and current pain | A technician must diagnose a failure from equipment manuals and past incidents, then plan the intervention; manual lookup across PDF manuals and scattered incident records is slow and error-prone, prolonging downtime |
| 5. What the agent does, in 3 sentences | The agent takes a failure description from a technician, searches the equipment manuals (PDF) and the synthetic incident log (CSV) for relevant context, and diagnoses the probable root cause. It then proposes a step-by-step intervention plan. Before any work order is created, a human reviews and approves the plan. |
| 6. Success criterion (metric and target) | First-time fix rate ≥ 80%; average diagnosis time reduced by at least 50% versus manual lookup |
| 7. Architecture: orchestration and agentic patterns | RAG + data tool, Plan-and-Execute orchestration, human-in-the-loop (HITL) gate before the work order; a planner decomposes the request and an executor runs retrieval/diagnosis/planning steps |
| 8. Tools: name, input, output, one line each | manual_search: query + equipment ID → relevant manual passages; incident_lookup: symptoms + equipment ID → similar past incidents; diagnose: retrieved context → probable root cause + confidence; plan_intervention: diagnosis + context → step-by-step plan; create_work_order: approved plan → work order |
| 9. Data sources: access, size, licence, personal data | Equipment manuals (PDF): local read-only, small corpus, vendor licence for internal use, no personal data; synthetic incident log (CSV): local read-only, small, internal licence, no personal data (synthetic) |
| 10. Human approval point: which action, who approves | Work-order creation / start of intervention; approved by the maintenance technician or shift supervisor |
| 11. LLM and stack choices, with any change from the defaults | Python 3.12; default instruction-tuned LLM for reasoning/RAG/plan generation; no changes from defaults |
| 12. Top 3 risks and fallback plan | 1) Wrong diagnosis from incomplete retrieval → flag low confidence, fall back to manual lookup. 2) Unsafe intervention → HITL gate blocks work order until supervisor reviews. 3) LLM hallucination of incident details → ground answers in sources with citations, verify against log before approval |
| 13. Demo scenario for December 9, in 3 steps | 1) Technician describes a failure (e.g., "pump overheating, error E12") to the agent. 2) Agent retrieves manual section and similar incidents, diagnoses the cause, and drafts an intervention plan. 3) Technician or supervisor approves the plan; the agent creates the work order |
