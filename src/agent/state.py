"""AgentState for the Industrial Maintenance Assistant (Person 3).

Shared state carried through every LangGraph node. Persisted by
AsyncSqliteSaver under a thread_id.
"""

from __future__ import annotations

from typing import Any
from langchain_core.messages import BaseMessage


class AgentState(dict):
    """Graph state — a dict subclass so LangGraph can merge updates."""

    # Input / request
    messages: list[BaseMessage]
    request: str
    thread_id: str

    # Identified asset / symptom
    asset_id: str
    equipment: str
    symptom: str
    symptom_id: int
    context: str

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
    approval: str
    work_order_id: str
    escalation_reason: str

    # Output
    final_answer: str