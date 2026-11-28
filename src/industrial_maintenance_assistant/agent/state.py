"""AgentState for the Industrial Maintenance Assistant (Person 3).

Shared state carried through every LangGraph node. Persisted by
SqliteSaver under a thread_id.
"""

from __future__ import annotations

from typing import Annotated, TypedDict

from langchain_core.messages import BaseMessage
from langgraph.graph.message import add_messages


class AgentState(TypedDict, total=False):
    """Graph state — TypedDict with reducer on messages."""

    messages: Annotated[list[BaseMessage], add_messages]
    request: str
    thread_id: str

    asset_id: str | None
    equipment: str | None
    symptom: str
    symptom_id: int | None
    candidates: list[dict]
    context: str

    evidence: list[dict]
    hypotheses: list[dict]
    diagnosis_status: str
    tool_calls_count: int

    plan: list[dict]
    current_step: int
    validation_errors: list[str]
    revision_count: int

    supervisor_comment: str
    approval: str
    approver: str
    reject_count: int
    plan_notes: str

    work_order_id: str
    escalation_reason: str
    final_answer: str