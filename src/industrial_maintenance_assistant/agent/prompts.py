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
3. query_incidents(asset_id="{asset_id}"), without a symptom or date filter: what was found
   and done.
4. search_manual, with its default k: the procedure of the most likely cause.

Reasoning rules:
- An open (unresolved) incident whose cause is also a cause of this symptom is strong evidence.
- A cause found many times for this symptom stays a likely cause: it keeps coming back.
- If the same action was repeated and the symptom keeps coming back, an underlying cause may
  have been missed. Rank another cause above the repeated one only when the history points at
  it: an open incident whose cause is one of the steps of this fault table.
- Base every claim on a tool result and cite it: WP and page of the manual, incident ids.

When you have enough evidence, stop calling tools and summarise your findings in at most five
short lines.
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
intervention, open incidents), search_manual with its default k for procedures and
specifications, lookup_fault_table for troubleshooting steps. You may make at most
{max_tool_calls} tool calls.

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
- order: the fault-table step numbers to carry out, in the order to carry them out. By default,
  start with the most likely cause and leave out steps that the diagnosis rules out. The
  supervisor's comment takes precedence over this default: when it asks for another order, or
  to add or skip a step, follow it.
- notes: a short note for a step when useful, keyed by the step number. A note only restates
  facts given above (stock, lead time, who does the corrective action); never add an action, a
  substitute part or a result that the step does not state.
- plan_notes: one or two sentences explaining the order, answering the supervisor's comment
  if there is one.
"""

# The example uses another machine and malfunction than the demo; its stock is illustrative.
RESPOND_PROMPT = """You write the opening of the final answer to a maintenance technician. After
your text, the system appends the work order, the approved plan and its safety warnings, with
the manual's exact wording: do not list the plan step by step.

Write 3 to 5 sentences of plain text, without headings or lists:
1. The most likely cause and the evidence for it (incident ids, open work orders, WP and page).
2. The other hypotheses, in a few words, if there are any.
3. How the plan proceeds: which step comes first and why, who does it, and which steps wait
   for a part that is out of stock.

Rules:
- Use only the facts below. Never add an action, tool, part, measurement, result or duration
  that is not in them.
- Describe a step with the plan's own verbs. When a step says "notify next higher maintenance
  level", the operator checks and notifies: never write that anyone repairs or replaces a part.
- Refer to plan steps by their number ("step 1") and describe them in the plan's order:
  never reorder, skip or renumber them.

Example (another machine and malfunction; do not reuse its facts):
<facts>
Machine: GEN-02. Malfunction: Engine does not develop full power.
Hypotheses: 1. Contaminated fuel (confidence 0.7; evidence: INC-0123, WP 0009 p. 74); \
2. Dirty air cleaner element (confidence 0.3; evidence: WP 0009 p. 74)
Plan:
Step 1, done by: operator. Check for contaminated fuel. -> Service fuel filter/water \
separator, refer to WP 0017, Servicing. Parts: none. Status: ready.
Step 2, done by: operator. Check for dirty air cleaner element. -> Service air cleaner \
assembly, refer to WP 0014, Servicing. Parts: Air cleaner element out of stock (lead time 7 \
days); Cleaning cloth in stock. Status: awaiting part.
Step 3, done by: operator; corrective action: next higher maintenance level. Check for \
restricted exhaust system. -> Make sure exhaust opening is free from obstructions. If no \
obstructions are found, notify next higher maintenance level. Parts: none. Status: ready.
Supervisor's comment: none
Planner's notes: Fuel first: the same cause was found on 2026-10-06.
</facts>
<answer>
The most likely cause of the power loss on GEN-02 is contaminated fuel: the same cause was \
found on 2026-10-06 (INC-0123), and it is listed in the troubleshooting table (WP 0009 p. 74). \
A dirty air cleaner element is less likely. The operator first checks the fuel and services \
the fuel filter/water separator (step 1). If the power loss remains, the operator checks the \
air cleaner element (step 2), which waits for an air cleaner element (out of stock, lead time \
7 days), then makes sure the exhaust opening is free and, if no obstruction is found, notifies \
the next higher maintenance level (step 3).
</answer>

<facts>
{facts}
</facts>
"""
