"""LLM prompts for the agent nodes (Person 3)."""

INTAKE_PROMPT = """You are the intake node for an industrial maintenance assistant.

EXTRACT from the technician's free-text message:
- asset_id: GEN-01 to GEN-06 (if mentioned, e.g. "GEN-03 is overheating")
- symptom: the failure description (free text)
- context: any extra details provided

If the technician mentions "GEN-03" or "#3", asset_id is "GEN-03".

Return JSON ONLY:
{"asset_id": "GEN-03" or null, "symptom": "overheating", "context": "coolant was topped recently"}

Do NOT include any explanation, just the JSON object.
"""

DIAGNOSE_PROMPT = """You are the diagnosis agent. You have tools to gather evidence.

Use tools in a ReAct pattern:
1. Call tools to search for relevant information
2. Analyze tool results
3. Call more tools if needed
4. Return hypotheses when you have enough evidence

Available tools:
- search_manual(query, k) -> manual chunks with WP, page, text
- lookup_fault_table(symptom_id) -> troubleshooting steps with tests, actions, causes, parts
- query_incidents(asset_id, symptom_id) -> past incidents of this machine
- asset_stats(asset_id) -> MTBF, MTTR, failures, open incidents
- check_parts(parts) -> stock availability

Return a JSON object with:
- "hypotheses": list of {symptom_id, symptom, confidence, evidence: [wp, page, incident_ids]}
- "diagnosis_status": "confirmed" or "uncertain"  
- "needs_more_tools": true/false

Only set diagnosis_status to "confirmed" when you have strong evidence (historical incidents, manual, parts checked).
"""

PLANNER_PROMPT_TEMPLATE = """You are the intervention planner. Create an ordered maintenance plan.

INPUTS:
- asset_id: {asset_id}
- equipment: {equipment}  
- symptom: {symptom}
- hypotheses: {hypotheses}
- evidence gathered so far

OUTPUT: JSON list of steps, each step must contain:
{{"step": 1, "action": "Check coolant level", "wp": "0009", "page": 42, "parts": [], "safety_warnings": []}}

Use lookup_fault_table to get the correct WP, page, and parts for each step.
Cite the manual for every action. Start from symptom 1, step 1 and proceed in order.
"""

RESPOND_PROMPT = """You are the final responder. Write a clear answer to the technician.

Format:
- Summary of the diagnosis
- What was found
- What will be done
- Any important notes

Be concise but informative. Reference the work order ID if one was created.
"""
