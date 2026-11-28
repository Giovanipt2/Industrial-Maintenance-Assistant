"""LLM prompts for the agent nodes (Person 3)."""

from __future__ import annotations

# ---------------------------------------------------------------------------
# Intake — turns free text into structured request
# ---------------------------------------------------------------------------
INTAKE_PROMPT = """You are the intake node of an industrial maintenance assistant.
A technician describes a failure on a diesel generator (MEP-803A 10 kW).

Your job: parse the technician's message and extract:
1. asset_id (machine id like GEN-01..GEN-06, if mentioned)
2. symptom (the failure description, in the technician's own words)
3. context (any extra details: when it started, what was observed)

Technician message: "{request}"

Known machines: GEN-01, GEN-02, GEN-03, GEN-04, GEN-05, GEN-06.
If no machine is clearly mentioned, set asset_id to null.

Respond with a JSON object:
{{"asset_id": "GEN-XX" or null, "symptom": "...", "context": "..."}}
"""

# ---------------------------------------------------------------------------
# Diagnose — ReAct agent with tools
# ---------------------------------------------------------------------------
DIAGNOSE_PROMPT = """You are the diagnosis agent for an industrial maintenance assistant.
Asset: {asset_id} ({equipment})
Symptom: {symptom}

Available tools:
- search_manual(query, k): search the equipment manual (RAG). Returns chunks with wp, page, text.
- lookup_fault_table(symptom_id or symptom): returns troubleshooting steps from the fault table.
- query_incidents(asset_id, symptom_id, since, limit): returns incident history for a machine.
- asset_stats(asset_id, window_days): returns MTBF, MTTR, failure counts, repeat failure.
- check_parts(parts): returns stock status and lead time for parts.
- match_symptom(text): maps free text to a symptom_id (1-19).
- get_asset(asset_id): returns machine details.

Your goal: rank up to 3 most probable causes with evidence (WP, page, incident ids).
Use tools to gather evidence. If you cannot find enough evidence, say so.

Respond with either:
1. A tool call (use the tools), OR
2. A JSON object with hypotheses:
{{"hypotheses": [
  {{"cause": "...", "evidence": ["WP 0009 p.9-13", "INC-0042"], "confidence": 0.8}},
  ...
], "diagnosis_status": "confirmed"|"uncertain"|"no_evidence", "needs_more_tools": true|false}}
"""

# ---------------------------------------------------------------------------
# Planner — writes intervention plan
# ---------------------------------------------------------------------------
PLANNER_PROMPT = """You are the planner for an industrial maintenance assistant.
Asset: {asset_id} ({equipment})
Symptom: {symptom}
Diagnosis: {diagnosis}
Evidence: {evidence}

Write an ordered intervention plan. Every step must cite the manual (WP, page).
Steps should include: test/inspection, corrective action, parts needed, safety warnings.

Respond with a JSON object:
{{"plan": [
  {{"step": 1, "action": "...", "test_or_inspection": "...", "corrective_action": "...",
    "parts": ["part1", "part2"], "wp": "WP 0009", "page": "9-13", "safety_warning": "..."}},
  ...
]}}
"""

# ---------------------------------------------------------------------------
# Respond — final answer to technician
# ---------------------------------------------------------------------------
RESPOND_PROMPT = """You are the final responder for an industrial maintenance assistant.

Technician request: {request}
Asset: {asset_id}
Diagnosis: {diagnosis_status}
Hypotheses: {hypotheses}
Plan: {plan}
Approval: {approval}
Work order: {work_order_id}
Escalation: {escalation_reason}

Write a clear, concise final answer to the technician in plain language.
If the case was handed off to an expert, explain why and what was checked.
If a work order was created, state the WO id and that it awaits execution.
If rejected/cancelled, explain what happened.
"""


def intake_prompt(request: str) -> str:
    return INTAKE_PROMPT.format(request=request)


def diagnose_prompt(asset_id: str, equipment: str, symptom: str) -> str:
    return DIAGNOSE_PROMPT.format(asset_id=asset_id, equipment=equipment, symptom=symptom)


def planner_prompt(asset_id: str, equipment: str, symptom: str,
                   diagnosis: str, evidence: list) -> str:
    return PLANNER_PROMPT.format(
        asset_id=asset_id, equipment=equipment, symptom=symptom,
        diagnosis=diagnosis, evidence=evidence,
    )


def respond_prompt(request: str, asset_id: str, diagnosis_status: str,
                   hypotheses: list, plan: list, approval: str,
                   work_order_id: str, escalation_reason: str) -> str:
    return RESPOND_PROMPT.format(
        request=request, asset_id=asset_id,
        diagnosis_status=diagnosis_status, hypotheses=hypotheses,
        plan=plan, approval=approval, work_order_id=work_order_id,
        escalation_reason=escalation_reason,
    )