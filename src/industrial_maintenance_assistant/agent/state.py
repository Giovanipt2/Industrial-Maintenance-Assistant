"""AgentState for the Industrial Maintenance Assistant (Person 3).

Shared state carried through every LangGraph node. Persisted by
AsyncSqliteSaver under a thread_id.
"""

from __future__ import annotations

from typing import Any
from typing_extensions import TypedDict

from langchain_core.messages import BaseMessage


class AgentState(TypedDict, total=False):
    """Graph state — TypedDict so LangGraph can validate and merge updates."""

    # Input / request
    messages: list[BaseMessage]
    request: str
    thread_id: str

    # Identified asset / symptom
    asset_id: str | None
    equipment: str | None
    symptom: str
    symptom_id: int | None
    context: str

    # Symptom candidates from match_symptom (top-3, §6.4)
    candidates: list[dict[str, Any]]

    # Diagnosis
    evidence: list[dict[str, Any]]
    hypotheses: list[dict[str, Any]]
    diagnosis_status: str
    tool_calls_count: int

    # Intervention plan
    plan: list[dict[str, Any]]
    current_step: int
    validation_errors: list[str]
    revision_count: int

    # Human-in-the-loop
    approval: str | None
    work_order_id: str | None
    escalation_reason: str | None

    # Routing helper (internal, not persisted as graph output)
    _next: str | None

    # Output
    final_answer: str | None