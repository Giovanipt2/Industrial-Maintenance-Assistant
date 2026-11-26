"""AgentState for the Industrial Maintenance Assistant (Person 3).

Shared state carried through every LangGraph node. Persisted by
``AsyncSqliteSaver`` under a ``thread_id``.
"""

from __future__ import annotations

from typing import Any
from langchain_core.messages import BaseMessage


class AgentState(dict):
    """Graph state — a dict subclass so LangGraph can merge updates."""

    # --- Input / request ---------------------------------------------------
    messages: list[BaseMessage]          # conversation history
    request: str                         # raw technician free text
    thread_id: str                       # checkpointer thread id

    # --- Identified asset / symptom --------------------------------------
    asset_id: str | None                 # e.g. "GEN-03"
    equipment: str | None                # e.g. "MEP-803A"
    symptom: str | None                  # technician's symptom description
    symptom_id: int | None               # matched fault-table symptom id
    context: str | None                  # extra context from intake

    # --- Diagnosis -------------------------------------------------------
    evidence: list[dict[str, Any]]       # citations (WP, page, incident ids)
    hypotheses: list[dict[str, Any]]     # up to 3 ranked hypotheses
    diagnosis_status: str | None         # "confirmed", "uncertain", "no_evidence"
    tool_calls_count: int                # counts toward max_tool_calls limit

    # --- Intervention plan -----------------------------------------------
    plan: list[dict[str, Any]]           # ordered steps with citations
    current_step: int                    # index of step being executed
    validation_errors: list[str]         # errors from validate node
    revision_count: int                  # how many times plan was revised

    # --- Human-in-the-loop -----------------------------------------------
    approval: str | None                 # "approve" | "edit" | "reject" | "cancel" | None
    work_order_id: str | None            # WO-xxxx id after creation
    escalation_reason: str | None        # why handoff_to_expert was triggered

    # --- Output ----------------------------------------------------------
    final_answer: str | None             # text returned to technician

    def __init__(self, **kwargs: Any):
        super().__init__(kwargs)
        # Ensure defaults for optional fields
        self.setdefault("messages", [])
        self.setdefault("request", "")
        self.setdefault("thread_id", "")
        self.setdefault("asset_id", None)
        self.setdefault("equipment", None)
        self.setdefault("symptom", None)
        self.setdefault("symptom_id", None)
        self.setdefault("context", None)
        self.setdefault("evidence", [])
        self.setdefault("hypotheses", [])
        self.setdefault("diagnosis_status", None)
        self.setdefault("tool_calls_count", 0)
        self.setdefault("plan", [])
        self.setdefault("current_step", 0)
        self.setdefault("validation_errors", [])
        self.setdefault("revision_count", 0)
        self.setdefault("approval", None)
        self.setdefault("work_order_id", None)
        self.setdefault("escalation_reason", None)
        self.setdefault("final_answer", None)