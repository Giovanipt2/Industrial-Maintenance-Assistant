"""Shared state of the agent graph (AgentState), persisted by the SQLite checkpointer.

Every node reads this state and returns a partial update. See docs/PROJECT_DEFINITION.md §5.2.
"""

import operator
from typing import Annotated, TypedDict

from langchain_core.messages import BaseMessage
from langgraph.graph.message import add_messages


class AgentState(TypedDict, total=False):
    """State carried through the 10 nodes of the agent graph, under one thread_id.

    Fields with a reducer accumulate over the run instead of being replaced:
    messages (LangGraph message merge), evidence and tool_log (lists appended),
    llm_calls and elapsed_s (summed). The other fields keep the last value written.

    intent is "diagnosis", "question" or "other". approval is the supervisor's last
    decision: "approve", "edit", "reject" or "cancel".
    """

    messages: Annotated[list[BaseMessage], add_messages]
    request: str
    thread_id: str
    intent: str
    asset_id: str | None
    equipment: str | None
    symptom: str
    symptom_id: int | None
    candidates: list[dict]
    context: str

    evidence: Annotated[list[dict], operator.add]
    hypotheses: list[dict]
    diagnosis_status: str
    tool_calls_count: int

    plan: list[dict]
    plan_notes: str
    current_step: int
    validation_errors: list[str]
    revision_count: int
    estimated_mttr_h: float | None
    priority: str
    priority_reason: str

    approval: str
    approver: str
    supervisor_comment: str
    reject_count: int

    work_order_id: str | None
    escalation_reason: str | None
    final_answer: str

    tool_log: Annotated[list[dict], operator.add]
    llm_calls: Annotated[int, operator.add]
    elapsed_s: Annotated[float, operator.add]
