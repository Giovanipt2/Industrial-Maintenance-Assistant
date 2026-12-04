"""Work orders written by the agent after the supervisor's approval.

Priority rule, numbering, Markdown document and one row per work order in a runtime
table. The incident log stays read-only: new work orders go to work_orders/ and
data/runtime/work_orders.db (docs/PROJECT_DEFINITION.md §6.3).
"""

import json
import re
import sqlite3
from contextlib import closing
from datetime import datetime

from industrial_maintenance_assistant import config
from industrial_maintenance_assistant.data_tools.store import connect_incidents
from industrial_maintenance_assistant.data_tools.tools import AssetStats

_WO_NUMBER = re.compile(r"WO-(\d+)")
_SCHEMA = """
CREATE TABLE IF NOT EXISTS work_orders (
    wo_id         TEXT PRIMARY KEY,
    created_at    TEXT NOT NULL,
    asset_id      TEXT NOT NULL,
    symptom_id    INTEGER,
    priority      TEXT NOT NULL,
    approver      TEXT NOT NULL,
    status        TEXT NOT NULL,
    plan_json     TEXT NOT NULL,
    markdown_file TEXT NOT NULL      -- file name in config.WORK_ORDERS_DIR
)
"""
OPEN_STATUS = "open"


def priority_for(stats: AssetStats) -> tuple[str, str]:
    """Decide the priority of a work order from the machine's statistics.

    "high" when the machine has an open (unresolved) incident or fails often (MTBF
    below config.PRIORITY_MTBF_DAYS), otherwise "normal".

    Args:
        stats: Result of asset_stats for the machine.

    Returns:
        (priority, reason), e.g. ("high", "open incident WO-0115").
    """
    reasons = []
    if stats["open_incidents"]:
        wo_ids = ", ".join(incident["wo_id"] for incident in stats["open_incidents"])
        reasons.append(f"open incident {wo_ids}")
    mtbf = stats["mtbf_days"]
    if mtbf is not None and mtbf < config.PRIORITY_MTBF_DAYS:
        reasons.append(f"MTBF {mtbf} days < {config.PRIORITY_MTBF_DAYS}")
    if reasons:
        return "high", "; ".join(reasons)
    return "normal", f"no open incident, MTBF not below {config.PRIORITY_MTBF_DAYS} days"


def next_wo_id() -> str:
    """Return the next work-order id, after the highest one in the log, the table and the files."""
    numbers = [0]
    with closing(connect_incidents()) as connection:
        numbers += _numbers(row[0] for row in connection.execute("SELECT wo_id FROM incidents"))
    if config.WORK_ORDERS_DB.is_file():
        with closing(sqlite3.connect(config.WORK_ORDERS_DB)) as connection:
            connection.executescript(_SCHEMA)
            numbers += _numbers(
                row[0] for row in connection.execute("SELECT wo_id FROM work_orders")
            )
    if config.WORK_ORDERS_DIR.is_dir():
        numbers += _numbers(path.stem for path in config.WORK_ORDERS_DIR.glob("WO-*.md"))
    return f"WO-{max(numbers) + 1:04d}"


def save_work_order(state: dict) -> str:
    """Write the approved work order as Markdown and record it in the runtime table.

    Args:
        state: The agent state after approval (asset, symptom, hypotheses, plan,
            priority, approver...).

    Returns:
        The new work-order id.
    """
    wo_id = next_wo_id()
    created_at = datetime.now().isoformat(timespec="minutes")
    config.WORK_ORDERS_DIR.mkdir(parents=True, exist_ok=True)
    path = config.WORK_ORDERS_DIR / f"{wo_id}.md"
    path.write_text(render_markdown(wo_id, state, created_at), encoding="utf-8")
    config.WORK_ORDERS_DB.parent.mkdir(parents=True, exist_ok=True)
    row = (
        wo_id,
        created_at,
        state.get("asset_id") or "",
        state.get("symptom_id"),
        state.get("priority") or "normal",
        state.get("approver") or "",
        OPEN_STATUS,
        json.dumps(state.get("plan", []), ensure_ascii=False),
        path.name,
    )
    with closing(sqlite3.connect(config.WORK_ORDERS_DB)) as connection:
        connection.executescript(_SCHEMA)
        connection.execute("INSERT INTO work_orders VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", row)
        connection.commit()
    return wo_id


def render_markdown(wo_id: str, state: dict, created_at: str) -> str:
    """Render the work order document: header table, diagnosis, plan, warnings, notes."""
    mttr = state.get("estimated_mttr_h")
    lines = [
        f"# Work order {wo_id}",
        "",
        "| Field | Value |",
        "|---|---|",
        f"| Machine | {state.get('asset_id')} ({state.get('equipment') or 'MEP-803A'}) |",
        f"| Symptom | {state.get('symptom_id')}: {state.get('symptom')} |",
        f"| Priority | {state.get('priority', 'normal')}: {state.get('priority_reason', '')} |",
        f"| Estimated duration (MTTR) | {f'{mttr} h' if mttr is not None else 'unknown'} |",
        f"| Approved by | {state.get('approver') or 'n/a'} |",
        f"| Created | {created_at} |",
        "",
        "## Diagnosis",
        "",
    ]
    for rank, hypothesis in enumerate(state.get("hypotheses", []), start=1):
        evidence = "; ".join(hypothesis.get("evidence", [])) or "none"
        lines.append(
            f"{rank}. {hypothesis.get('cause')} (step {hypothesis.get('step')}, confidence "
            f"{hypothesis.get('confidence')}). Evidence: {evidence}"
        )
    lines += ["", "## Plan", "", "| # | Action | Done by | Parts | Status | Reference |"]
    lines.append("|---|---|---|---|---|---|")
    for step in state.get("plan", []):
        parts = ", ".join(step.get("parts", [])) or "none"
        lines.append(
            f"| {step.get('step')} | {step.get('action')} | {step.get('done_by', 'operator')} | "
            f"{parts} | {step.get('status', 'ready')} | WP {step.get('wp')} p. {step.get('page')} |"
        )
    warnings = sorted(
        {w for step in state.get("plan", []) for w in step.get("safety_warnings", [])}
    )
    if warnings:
        lines += ["", "## Safety warnings", "", *(f"- {warning}" for warning in warnings)]
    notes = [state.get("plan_notes"), state.get("supervisor_comment")]
    if any(notes):
        lines += ["", "## Notes", "", *(f"- {note}" for note in notes if note)]
    return "\n".join(lines) + "\n"


def _numbers(ids: object) -> list[int]:
    """Numbers of the WO-xxxx ids among the given strings."""
    return [int(match.group(1)) for text in ids if text and (match := _WO_NUMBER.fullmatch(text))]
