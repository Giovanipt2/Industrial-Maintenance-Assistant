"""Streamlit app of the maintenance assistant: chat, live agent timeline, graph and approval.

Run with `uv run streamlit run app/streamlit_app.py` (the model is config.LLM_MODEL).
The app talks to the agent only through industrial_maintenance_assistant.agent.api.
"""

import uuid

import streamlit as st
from run_view import (
    describe_event,
    graph_dot,
    hypothesis_rows,
    plan_order,
    plan_rows,
    waiting_hint,
)

from industrial_maintenance_assistant import config
from industrial_maintenance_assistant.agent import api

SUPERVISOR = "M. Dupont"
DEMO_COMMENT = "Do the coolant check first, the operator can do it now."
# The cases of the live demo, in its order (validated in eval/scenarios.jsonl, tag "demo").
DEMO_CASES = [
    (
        "Diagnosis: GEN-03 overheating",
        "GEN-03 is overheating again, temperature light after 2 h under load",
    ),
    ("Question: GEN-03 history", "How many times has GEN-03 overheated in the last 180 days?"),
    ("Out of scope", "What is the best pizza place in Paris?"),
    ("Not in the manual", "GEN-02: the access door latch is broken"),
    ("Diagnosis: GEN-05 misfires", "GEN-05 runs rough and misfires again"),
    ("Question: the manual", "How do I add coolant to the generator?"),
]
WORK_ORDER_MARKER = "\n\nWork order "


def new_run(message: str | None = None) -> dict:
    """Session values of a new conversation; with a message, its start is queued."""
    return {
        "thread_id": f"ui-{uuid.uuid4().hex[:8]}" if message else None,
        "request": message,
        "action": ("start", message) if message else None,
        "lines": [],
        "visited": [],
        "plans": [],
        "symptom_id": None,
        "pending": None,
    }


def start_conversation(message: str) -> None:
    """Start a new conversation for a technician's message (button callback)."""
    st.session_state.update(new_run(message))


def clear_conversation() -> None:
    """Forget the current conversation (button callback)."""
    st.session_state.update(new_run())


def fill_demo_comment() -> None:
    """Put the demo's rejection comment in the comment field (button callback)."""
    st.session_state.comment = DEMO_COMMENT


def send_decision(kind: str) -> None:
    """Queue the supervisor's decision for the paused run (approval button callback)."""
    decision = {"decision": kind, "approver": st.session_state.approver}
    if kind == "reject":
        decision["comment"] = st.session_state.comment
        st.session_state.plans[-1]["comment"] = st.session_state.comment
    st.session_state.update(action=("resume", decision), pending=None)


def graph_edges() -> list[tuple[str, str, bool]]:
    """Edges of the compiled agent graph, as (source, target, conditional)."""
    graph = api.get_graph().get_graph()
    return [(edge.source, edge.target, edge.conditional) for edge in graph.edges]


def record(event: dict) -> str:
    """Store what the app needs from one event and return its timeline line ("" for none)."""
    state = st.session_state
    line = describe_event(event, state.symptom_id)
    node, update = event["node"], event.get("update", {})
    if node != "end":
        state.visited.append(node)
    if node == "intake":
        state.symptom_id = update.get("symptom_id")
    if "interrupt_value" in event:
        question = event["interrupt_value"]
        state.pending = question
        state.plans.append(
            {
                "order": plan_order(question["plan"]),
                "notes": question["plan_notes"],
                "comment": None,
            }
        )
    if line:
        state.lines.append(f"**{node}** · {line}")
    return state.lines[-1] if line else ""


def run_action(status: object, graph_box: object, edges: list[tuple[str, str, bool]]) -> None:
    """Stream the queued start or resume, writing each node's line and the graph live."""
    kind, payload = st.session_state.action
    st.session_state.action = None
    thread_id = st.session_state.thread_id
    events = (
        api.start_run(payload, thread_id) if kind == "start" else api.resume_run(thread_id, payload)
    )
    for event in events:
        line = record(event)
        if line:
            status.markdown(line)
        graph_box.graphviz_chart(graph_dot(edges, st.session_state.visited, event["node"]))
        hint = waiting_hint(event)
        if hint:
            status.update(label=f"Running: {hint}…")
    paused = st.session_state.pending is not None
    label = "Paused for the supervisor's approval" if paused else "Run finished"
    status.update(label=label, state="complete")


def show_sidebar() -> None:
    """Demo cases, the demo comment, a new conversation and the model in use."""
    with st.sidebar:
        st.header("Live demo")
        st.caption(f"Model: {config.LLM_MODEL}")
        for label, message in DEMO_CASES:
            st.button(label, on_click=start_conversation, args=(message,), width="stretch")
        st.divider()
        st.button("Fill the demo comment", on_click=fill_demo_comment, width="stretch")
        st.button("New conversation", on_click=clear_conversation, width="stretch")


def show_revision(before: dict, after: dict) -> None:
    """The plan before and after the supervisor's rejection, side by side."""
    left, right = st.columns(2)
    with left:
        st.markdown("**Previous plan**")
        st.write(before["order"])
        st.caption(f'Supervisor: "{before["comment"]}"')
    with right:
        st.markdown("**Revised plan**")
        st.write(after["order"])
        st.caption(f"Planner: {after['notes']}")


def show_approval(question: dict) -> None:
    """The approval panel: revision, hypotheses, priority, plan and the decision buttons."""
    st.subheader("Supervisor approval")
    plans = st.session_state.plans
    if len(plans) > 1:
        show_revision(plans[-2], plans[-1])
    machine, priority, duration = st.columns(3)
    machine.metric("Machine", question["asset_id"])
    priority.metric("Priority", question["priority"] or "-", help=question["priority_reason"])
    mttr = question["estimated_mttr_h"]
    duration.metric("Estimated duration", f"{mttr} h" if mttr is not None else "-")
    st.markdown("**Hypotheses**")
    st.dataframe(hypothesis_rows(question["hypotheses"]), hide_index=True)
    st.markdown(f"**Plan** · {plan_order(question['plan'])}")
    st.dataframe(plan_rows(question["plan"]), hide_index=True)
    for error in question["validation_errors"]:
        st.error(error)
    st.text_input("Approver", key="approver")
    st.text_input("Comment (required to reject)", key="comment")
    approve, reject, cancel = st.columns(3)
    approve.button("Approve", type="primary", on_click=send_decision, args=("approve",))
    reject.button(
        "Reject with comment",
        on_click=send_decision,
        args=("reject",),
        disabled=not st.session_state.comment,
    )
    cancel.button("Cancel", on_click=send_decision, args=("cancel",))


def show_result(result: dict) -> None:
    """The final answer, the work order and the run's metrics."""
    st.subheader("Result")
    status, calls, tools, elapsed = st.columns(4)
    status.metric("Status", result["status"])
    calls.metric("LLM calls", result["llm_calls"])
    tools.metric("Tool calls", len(result["tool_calls"]))
    elapsed.metric("Agent time", f"{result['elapsed_s']:.0f} s")
    answer = result["final_answer"] or ""
    if result["status"] == "completed":
        opening, marker, plan_text = answer.partition(WORK_ORDER_MARKER)
        st.markdown(opening)
        show_work_order(result["work_order_id"])
        with st.expander("Plan as written in the final answer"):
            st.text(marker.strip() + " " + plan_text if marker else answer)
    elif result["status"] == "answered":
        st.markdown(answer)
    elif result["status"] == "escalated":
        st.warning(result["escalation_reason"])
        st.text(answer)
    else:
        st.info(answer)


def show_work_order(work_order_id: str) -> None:
    """Preview of the work-order file written by the agent."""
    path = config.WORK_ORDERS_DIR / f"{work_order_id}.md"
    with st.expander(f"Work order {work_order_id} ({path.name})", expanded=True):
        st.markdown(path.read_text(encoding="utf-8") if path.is_file() else "File not found.")


def main() -> None:
    """Lay out the page and run the queued agent action, if any."""
    st.set_page_config(page_title="Industrial Maintenance Assistant", layout="wide")
    for key, value in {**new_run(), "approver": SUPERVISOR, "comment": ""}.items():
        st.session_state.setdefault(key, value)
    show_sidebar()
    st.title("Industrial Maintenance Assistant")
    st.caption("Fleet of six MEP-803A 10 kW generator sets · manual TM 9-6115-642-10")
    state = st.session_state
    edges = graph_edges()
    timeline, graph = st.columns([3, 2], gap="large")
    with graph:
        st.markdown("**Agent graph** · amber: last node · lilac: visited")
        graph_box = st.empty()
    with timeline:
        if state.request:
            st.chat_message("user").write(state.request)
        if state.lines or state.action:
            running = state.action is not None
            status = st.status(
                "Running…" if running else "Agent timeline",
                expanded=True,
                state="running" if running else "complete",
            )
            for line in state.lines:
                status.markdown(line)
            if running:
                run_action(status, graph_box, edges)
        if state.pending:
            show_approval(state.pending)
        elif state.thread_id:
            show_result(api.get_result(state.thread_id))
    last = state.visited[-1] if state.visited else None
    graph_box.graphviz_chart(graph_dot(edges, state.visited, last))
    message = st.chat_input("Describe a malfunction on a machine, or ask a question")
    if message:
        start_conversation(message)
        st.rerun()


main()
