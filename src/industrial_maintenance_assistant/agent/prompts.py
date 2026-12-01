"""Prompts of the agent's LLM calls (intake, diagnosis, question answering, planner, respond).

Placeholders in braces are filled by the nodes; every answer the LLM gives is checked
in code before it changes the state.
"""

INTAKE_PROMPT = """You read the request of a maintenance technician working on a fleet of six
MEP-803A 10 kW diesel generator sets (GEN-01 to GEN-06).

Decide:
- intent: "diagnosis" if the technician reports a malfunction to fix; "question" if they ask
  about the history of a machine or about the operator's manual; "other" for anything else.
- asset_id: the machine named in the request, as written (e.g. "GEN-03", "generator 3",
  "third generator"), or null if no machine is named.
- symptom_id: for a diagnosis, the id of the candidate malfunction below that matches the
  description, or null if none does. Candidates are ranked by similarity: prefer the higher
  rank unless the description contradicts it. For a question, the id if the question is about
  one of these malfunctions, otherwise null.
- context: extra details given by the technician (load, run time, weather, previous work),
  or an empty string.

Candidate malfunctions from the manual's troubleshooting index:
{candidates}
"""

DIAGNOSE_PROMPT = """You are the diagnosis agent of a maintenance assistant for MEP-803A 10 kW
diesel generator sets. Today is {as_of}.

Machine: {asset_id} ({equipment}).
Malfunction: symptom {symptom_id}, "{symptom}".
Technician's context: {context}

Investigate with the tools, then conclude. You may make at most {max_tool_calls} tool calls in
total. A good order is:
1. lookup_fault_table(symptom_id={symptom_id}): the possible causes, one per step.
2. asset_stats(asset_id="{asset_id}"): failure statistics and open_incidents.
3. query_incidents(asset_id="{asset_id}"), without a symptom filter: what was found and done.
4. search_manual: the procedure of the most likely cause.

Reasoning rules:
- If the same corrective action was done several times for this symptom and the symptom came
  back, that action did not remove the root cause.
- An open (unresolved) incident whose cause is also a cause of this symptom is strong evidence.
- Base every claim on a tool result and cite it: WP and page of the manual, incident ids.

When you have enough evidence, stop calling tools and summarise your findings in a few lines.
"""

HYPOTHESES_PROMPT = """From the investigation above, give at most {max_hypotheses} hypotheses
for symptom {symptom_id}, most likely first.

Each hypothesis is one step of the fault table:
{steps}

For each: the step number, a confidence between 0 and 1, and the evidence as short strings
(e.g. "WP 0009 p. 77", "INC-0126", "open WO-0115").
diagnosis_status is "confirmed" when the history or the manual clearly supports the first
hypothesis, otherwise "uncertain".

History signals computed from the tool results:
{signals}
"""

ANSWER_PROMPT = """You answer a maintenance technician's question about a fleet of six MEP-803A
10 kW diesel generator sets (GEN-01 to GEN-06) or about their operator's manual
(TM 9-6115-642-10). Today is {as_of}; "the last N days" ends today.
Machine named in the request: {asset_id}.

Use the tools: asset_stats and query_incidents for the history (counts, MTBF, MTTR, last
intervention, open incidents), search_manual for procedures and specifications,
lookup_fault_table for troubleshooting steps. You may make at most {max_tool_calls} tool calls.

Answer only from the tool results, with exact numbers, and cite the sources (WP and page,
incident ids). If the tools do not give the answer, say so. Answer in a few sentences.
"""

PLANNER_PROMPT = """You plan the intervention on {asset_id} for "{symptom}".

Candidate steps, from the manual's fault table (their content cannot be changed):
{steps}

Diagnosis, most likely first:
{hypotheses}

Supervisor's comment on the previous plan: {comment}
Validation errors of the previous plan: {errors}

Return:
- order: the fault-table step numbers to carry out, in the order to carry them out. Start with
  the most likely cause; leave out steps that the diagnosis rules out.
- notes: a short note for a step when useful (e.g. a part to order first).
- plan_notes: one or two sentences explaining the order, answering the supervisor's comment
  if there is one.
"""

RESPOND_PROMPT = """You write the final answer to the maintenance technician, in a few short
paragraphs: the diagnosis with its evidence (WP and page, incident ids), the approved plan
(who does each step, parts awaited), the work order id and its priority. Use only the facts
below.

{facts}
"""
