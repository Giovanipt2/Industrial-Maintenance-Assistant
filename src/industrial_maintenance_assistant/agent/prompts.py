"""LLM prompts for the agent nodes (Person 3)."""

INTAKE_PROMPT = """You are the intake node for an industrial maintenance assistant.

EXTRACT from the technician's free-text message:
- asset_id: GEN-01 to GEN-06 (if mentioned, e.g. "GEN-03 is overheating"), otherwise null
- symptom: the failure description (free text)
- context: any extra details provided

Return JSON ONLY:
{"asset_id": "GEN-03" or null, "symptom": "overheating", "context": "coolant topped recently"}

Do NOT include any explanation, just the JSON object.
"""

INTAKE_WITH_CANDIDATES_PROMPT = """You are the intake node. The symptom candidates from match_symptom are:

{candidates}

The technician said: "{symptom}"

Choose ONE symptom_id that best matches from the candidates above, or respond with null if no candidate fits.
Candidates are ranked by similarity; prefer the higher rank unless the description contradicts it.
Answer null if no candidate describes the problem.

Respond with JSON: {{"symptom_id": 11}} or {{"symptom_id": null}}
"""

DIAGNOSE_PROMPT = """You are the diagnosis agent for an industrial maintenance assistant.

CONTEXT:
- asset_id: {asset_id}
- equipment: {equipment}
- symptom: {symptom}
- symptom_id: {symptom_id}

Use tools in a ReAct pattern to gather evidence:
1. Call tools to search for relevant information
2. Analyze tool results
3. Call more tools if needed (up to {max_tool_calls} total)
4. Return hypotheses when you have enough evidence

Available tools:
- search_manual(query, k) -> manual chunks with WP, page, text
- lookup_fault_table(symptom_id) -> troubleshooting steps with tests, actions, causes, parts
- query_incidents(asset_id, symptom_id) -> past incidents of this machine
- asset_stats(asset_id) -> MTBF, MTTR, failures, open incidents

Call tools in this order: lookup_fault_table → query_incidents(asset_id, symptom_id) → asset_stats → answer.

Return a JSON object with:
- "hypotheses": list of {{symptom_id, symptom, confidence, evidence: [wp, page, incident_ids]}}
- "diagnosis_status": "confirmed" or "uncertain"
- "needs_more_tools": true/false

Only set diagnosis_status to "confirmed" when you have strong evidence (historical incidents, manual, parts checked).
"""

PLANNER_PROMPT = """You are the intervention planner. Create an ordered maintenance plan.

INPUTS:
- asset_id: {asset_id}
- equipment: {equipment}
- symptom: {symptom}
- hypotheses: {hypotheses}
- plan_steps: {plan_steps}
- supervisor_comment: {supervisor_comment}

The plan_steps above are ALREADY built from the fault table (lookup_fault_table) with
correct WP, page, parts, cause, and test_or_inspection for each step of the symptom.
Do NOT invent new WP, page, or parts values.

If supervisor_comment is non-empty, the previous plan was rejected for that reason;
revise the plan accordingly.

YOUR TASK: Review, order, and prioritize these steps. You may:
- Reorder steps if a different sequence makes sense
- Skip steps that are not relevant for this specific case
- Add safety_warnings based on the test_or_inspection descriptions
- Adjust the step numbering (1, 2, 3...)

OUTPUT: A JSON object with a single key "plan" containing a list of steps.
Each step must keep its wp, page, parts, cause, and test_or_inspection from plan_steps.
Only the action text and order may be adjusted.

Return JSON ONLY: {{"plan": [...]}}.
"""

RESPOND_PROMPT = """You are the final responder. Write a clear answer to the technician.

CONTEXT:
- asset_id: {asset_id}
- symptom: {symptom}
- diagnosis_status: {diagnosis_status}
- hypotheses: {hypotheses}
- plan: {plan}
- evidence: {evidence}
- work_order_id: {work_order_id}
- escalation_reason: {escalation_reason}

Format your answer:
- Summary of the diagnosis
- What was found (with evidence: WP, page, incident ids)
- What will be done (intervention plan steps)
- Work order reference (if one was created)
- Any important notes

Be concise but informative.
"""
