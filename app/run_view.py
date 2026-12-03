"""How the Streamlit app shows a run: one sentence per node, tables and the live graph.

Pure functions over the events of agent.api.start_run / resume_run ({node, update, done},
plus interrupt_value at the approval), so they are tested without Ollama or Streamlit.
"""

from collections import Counter

PAUSED = "Paused: waiting for the supervisor's decision."
REPEATED_MIN = 2
MAX_PAGES_SHOWN = 3
VISITED_FILL = "#E9E5FB"
LAST_FILL = "#FFC857"
NODE_BORDER = "#6C5FC7"
TERMINALS = ("__start__", "__end__")
# Layout of the graph: the path of a diagnosis from top to bottom, two nodes beside it, and
# the edges that go back up, which must not change the order of the path.
SPINE = (
    "__start__",
    "intake",
    "diagnose_agent",
    "planner",
    "executor",
    "validate",
    "human_approval",
    "create_work_order",
    "respond",
    "__end__",
)
# Side nodes and the spine node of their row; diagnose_tools goes right, handoff_to_expert left,
# so the long edges to the hand-off all run down the left side.
SIDE_NODES = {"diagnose_tools": "diagnose_agent", "handoff_to_expert": "create_work_order"}
LEFT_OF_SPINE = ("handoff_to_expert",)
BACK_EDGES = {
    ("diagnose_tools", "diagnose_agent"),
    ("validate", "planner"),
    ("human_approval", "planner"),
    ("human_approval", "executor"),
    ("executor", "executor"),
}
SPINE_WEIGHT = 10
# Drawing size in inches with ratio=fill: the same shape as the app's graph box, so the
# drawing fills the box instead of shrinking to its width. Streamlit's CSS sets one text size
# in drawing units and ignores the DOT fontsize, so a smaller drawing, enlarged to the same
# box, shows larger text with the same boxes and layout.
GRAPH_SIZE = "4.6,4.3!"


def describe_event(event: dict, symptom_id: int | None = None) -> str:
    """Say in one sentence what a node did, from its stream event.

    Args:
        event: An event of agent.api.start_run or resume_run.
        symptom_id: The malfunction chosen by intake, used to spot repeated actions.

    Returns:
        The sentence, or "" for the end event.
    """
    if "interrupt_value" in event:
        return PAUSED
    update = event.get("update", {})
    describe = _DESCRIBERS.get(event["node"])
    return describe(update, symptom_id) if describe else ""


def waiting_hint(event: dict) -> str:
    """Say which node runs next, while the app waits for it; "" when nothing is pending."""
    node, update = event["node"], event.get("update", {})
    if "interrupt_value" in event or update.get("escalation_reason"):
        return ""
    if node == "diagnose_agent":
        if _last_tool_calls(update):
            return "diagnose_tools: running the tools"
        return "planner: ordering the fault-table steps" if update.get("hypotheses") else ""
    if node == "human_approval":
        return {
            "approve": "create_work_order: writing the work order",
            "reject": "planner: revising the plan with the supervisor's comment",
            "edit": "executor: preparing the edited plan",
        }.get(update.get("approval", ""), "")
    return _NEXT_HINTS.get(node, "")


def plan_order(plan: list[dict]) -> str:
    """The plan as fault-table steps in order, e.g. "5 Loose fan belt → 2 Low coolant level"."""
    return " → ".join(f"{step['fault_step']} {step['cause']}" for step in plan)


def hypothesis_rows(hypotheses: list[dict]) -> list[dict]:
    """Rows of the hypotheses table of the approval panel."""
    return [
        {
            "Cause": h["cause"],
            "Confidence": h["confidence"],
            "Evidence": ", ".join(h.get("evidence", [])),
        }
        for h in hypotheses
    ]


def plan_rows(plan: list[dict]) -> list[dict]:
    """Rows of the plan table of the approval panel, with the manual's wording."""
    return [
        {
            "Step": step["step"],
            "Check": step["test_or_inspection"],
            "Corrective action": step["action"],
            "Done by": step.get("done_by", ""),
            "Parts": parts_text(step.get("parts_status", [])),
            "Status": step.get("status", ""),
            "Manual": f"WP {step['wp']} p. {step['page']}, fault-table step {step['fault_step']}",
        }
        for step in plan
    ]


def demote_headings(markdown: str, levels: int = 2) -> str:
    """Make the Markdown headings of a work order smaller, to show it inside the page."""
    return "\n".join(
        "#" * levels + line if line.startswith("#") else line for line in markdown.splitlines()
    )


def parts_text(parts_status: list[dict]) -> str:
    """Parts of a prepared step and their stock, e.g. "Fan belt: in stock"."""
    return "; ".join(_availability(part) for part in parts_status) or "none"


def graph_dot(edges: list[tuple[str, str, bool]], visited: list[str], last: str | None) -> str:
    """Graphviz source of the agent graph, with the visited nodes and the last one coloured.

    The main path of a diagnosis is drawn as one vertical line (SPINE); diagnose_tools and
    handoff_to_expert sit beside it (SIDE_NODES), and the edges that go back up
    (BACK_EDGES) do not move the line, so few edges cross.

    Args:
        edges: (source, target, conditional) of the compiled graph.
        visited: Nodes run so far in this conversation.
        last: The node that produced the last event.

    Returns:
        A DOT string for st.graphviz_chart; conditional edges are dashed.
    """
    nodes = sorted({name for edge in edges for name in edge[:2]})
    lines = [
        "digraph agent {",
        f'  rankdir=TB; nodesep=0.35; ranksep=0.3; splines=true; size="{GRAPH_SIZE}"; ratio=fill;',
        f'  node [shape=box, style="rounded,filled", fillcolor=white, color="{NODE_BORDER}", '
        # fixedsize: the boxes keep their size whatever width Graphviz expects for the text.
        "width=2.3, height=0.5, fixedsize=true, penwidth=1.5];",
        '  edge [color="#999999", arrowsize=0.6];',
    ]
    for name in nodes:
        fill = LAST_FILL if name == last else VISITED_FILL if name in visited else "white"
        shape = ", shape=oval" if name in TERMINALS else ""
        lines.append(f'  "{name}" [fillcolor="{fill}"{shape}];')
    for side, spine_node in SIDE_NODES.items():
        lines.append(f'  {{ rank=same; "{spine_node}"; "{side}"; }}')
        if side in LEFT_OF_SPINE:
            lines.append(f'  "{side}" -> "{spine_node}" [style=invis];')
    spine_edges = set(zip(SPINE, SPINE[1:], strict=False))
    for source, target, conditional in edges:
        attributes = ["style=dashed"] if conditional else []
        if (source, target) in spine_edges:
            attributes.append(f"weight={SPINE_WEIGHT}")
        if (source, target) in BACK_EDGES:
            attributes.append("constraint=false")
        listed = f" [{', '.join(attributes)}]" if attributes else ""
        lines.append(f'  "{source}" -> "{target}"{listed};')
    lines.append("}")
    return "\n".join(lines)


def _availability(part: dict) -> str:
    """Stock of one part (check_parts result) in words."""
    if part["in_stock"]:
        return f"{part['item']}: in stock"
    return f"{part['item']}: out of stock ({part['lead_time_days']} days)"


def _last_tool_calls(update: dict) -> list[dict]:
    """Tool calls of the LLM message in a diagnose_agent update."""
    messages = update.get("messages", [])
    return (messages[-1].get("tool_calls") or []) if messages else []


def _call_text(call: dict) -> str:
    """A tool call as code, e.g. 'asset_stats(asset_id="GEN-03")'."""
    args = ", ".join(f"{key}={value!r}" for key, value in call["args"].items())
    return f"{call['name']}({args})"


def _intake(update: dict, symptom_id: int | None) -> str:
    """Intent, machine and malfunction chosen by intake, or the hand-off reason."""
    intent = update.get("intent", "unknown")
    if update.get("escalation_reason"):
        return f"Intent: {intent}. Hand-off: {update['escalation_reason']}."
    asset = update.get("asset_id") or "the fleet"
    chosen = update.get("symptom_id")
    if chosen is None:
        return f"Intent: {intent}, about {asset}."
    similarity = next(
        (c["similarity"] for c in update.get("candidates", []) if c["symptom_id"] == chosen), None
    )
    score = f" (similarity {similarity:.2f})" if similarity is not None else ""
    return f'Intent: {intent} on {asset}. Malfunction {chosen}: "{update["symptom"]}"{score}.'


def _diagnose_agent(update: dict, symptom_id: int | None) -> str:
    """Tool calls asked by the LLM, its hypotheses, or its written answer."""
    if update.get("escalation_reason"):
        return f"Hand-off: {update['escalation_reason']}."
    calls = _last_tool_calls(update)
    if calls:
        return "Asks for " + ", ".join(_call_text(call) for call in calls) + "."
    hypotheses = update.get("hypotheses")
    if not hypotheses:
        return "Writes the answer from the tool results."
    ranked = " · ".join(f"{h['cause']} {h['confidence']}" for h in hypotheses)
    return f"Hypotheses: {ranked} (diagnosis {update.get('diagnosis_status', 'uncertain')})."


def _diagnose_tools(update: dict, symptom_id: int | None) -> str:
    """What the tool results contain, source by source."""
    evidence = update.get("evidence", [])
    parts = []
    steps = [e for e in evidence if e["source"] == "fault_table"]
    if steps:
        parts.append(f"fault table: {len(steps)} steps")
    for stats in (e for e in evidence if e["source"] == "asset_stats"):
        text = f"statistics: {stats['failures_last_window']} failures, MTBF {stats['mtbf_days']} d"
        opened = [f"open {i['wo_id']} ({i['cause']})" for i in stats.get("open_incidents", [])]
        parts.append(", ".join([text, *opened]))
    incidents = [e for e in evidence if e["source"] == "incidents"]
    if incidents:
        parts.append(_history_text(incidents, symptom_id))
    pages = list(
        dict.fromkeys(f"WP {e['wp']} p. {e['page']}" for e in evidence if e["source"] == "manual")
    )
    if pages:
        parts.append("manual: " + ", ".join(pages[:MAX_PAGES_SHOWN]))
    if not parts:
        return "The tools returned no result."
    text = " · ".join(parts)
    return f"{text[0].upper()}{text[1:]}."


def _history_text(incidents: list[dict], symptom_id: int | None) -> str:
    """Number of incidents, and the actions repeated for this malfunction."""
    actions = Counter(i["action"] for i in incidents if i["symptom_id"] == symptom_id)
    repeated = [f'"{action}" ×{n}' for action, n in actions.most_common() if n >= REPEATED_MIN]
    text = f"history: {len(incidents)} incidents"
    return f"{text}, for this malfunction {', '.join(repeated)}" if repeated else text


def _planner(update: dict, symptom_id: int | None) -> str:
    """Order chosen by the planner and its explanation."""
    notes = update.get("plan_notes", "")
    return f"Order: {plan_order(update.get('plan', []))}." + (
        f' Planner: "{notes}"' if notes else ""
    )


def _executor(update: dict, symptom_id: int | None) -> str:
    """Stock, status and who does the step just prepared; the priority on the first one."""
    plan, index = update.get("plan", []), update.get("current_step", 0) - 1
    if not 0 <= index < len(plan):
        return "Prepares a plan step."
    step = plan[index]
    text = (
        f"Step {step['step']} ({step['cause']}): {step.get('status')}; "
        f"parts {parts_text(step.get('parts_status', []))}; done by {step.get('done_by')}."
    )
    if update.get("priority"):
        text += f" Priority {update['priority']} ({update.get('priority_reason')})."
    return text


def _validate(update: dict, symptom_id: int | None) -> str:
    """Result of the checks of the plan."""
    if update.get("escalation_reason"):
        return f"Hand-off: {update['escalation_reason']}."
    errors = update.get("validation_errors", [])
    if errors:
        return "Errors: " + "; ".join(errors)
    return "Manual pages, parts and safety warnings checked: no error."


def _human_approval(update: dict, symptom_id: int | None) -> str:
    """Decision of the supervisor after the pause."""
    who = update.get("approver") or "Supervisor"
    comment = update.get("supervisor_comment")
    text = f"{who}: {update.get('approval')}" + (f' ("{comment}")' if comment else "") + "."
    if update.get("escalation_reason"):
        text += f" Hand-off: {update['escalation_reason']}."
    return text


def _create_work_order(update: dict, symptom_id: int | None) -> str:
    """Work order written after the approval."""
    if update.get("work_order_id"):
        return f"Work order {update['work_order_id']} written (Markdown file + work-order table)."
    return f"No work order: {update.get('escalation_reason')}."


def _handoff(update: dict, symptom_id: int | None) -> str:
    """Reason of the hand-off to an expert."""
    return f"Hand-off to an expert, no work order: {update.get('escalation_reason')}."


def _respond(update: dict, symptom_id: int | None) -> str:
    """The final answer is ready."""
    return "Final answer written."


_DESCRIBERS = {
    "intake": _intake,
    "diagnose_agent": _diagnose_agent,
    "diagnose_tools": _diagnose_tools,
    "planner": _planner,
    "executor": _executor,
    "validate": _validate,
    "human_approval": _human_approval,
    "create_work_order": _create_work_order,
    "handoff_to_expert": _handoff,
    "respond": _respond,
}

# Next node after the ones whose successor does not depend on what they returned.
_NEXT_HINTS = {
    "intake": "diagnose_agent: choosing the tools to call",
    "diagnose_tools": "diagnose_agent: reading the results (ranking hypotheses takes longest)",
    "planner": "executor: checking parts, stock and safety warnings",
    "create_work_order": "respond: writing the final answer",
    "handoff_to_expert": "respond: writing the answer",
}
