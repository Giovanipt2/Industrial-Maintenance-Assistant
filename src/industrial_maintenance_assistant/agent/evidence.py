"""Evidence gathered by the diagnosis: records of tool results, history signals and sources.

diagnose_tools turns each tool result into evidence records; the diagnosis gets the
history signals computed from them; respond and the work order cite them as sources.
"""

from collections import defaultdict

MANUAL, FAULT_TABLE, INCIDENTS, STATS = "manual", "fault_table", "incidents", "asset_stats"
REPEATED_ACTION_MIN = 2


def evidence_records(tool_name: str, args: dict, result: object) -> list[dict]:
    """Turn one tool result into evidence records (one per chunk, step or incident).

    Args:
        tool_name: Name of the tool that was called.
        args: Its arguments.
        result: Its return value.

    Returns:
        Records with a "source" key; an empty list for an unknown tool.
    """
    if tool_name == "search_manual":
        return [
            {"source": MANUAL, "query": args.get("query", "")}
            | {key: chunk[key] for key in ("chunk_id", "wp", "wp_title", "page", "pages", "text")}
            for chunk in result
        ]
    if tool_name == "lookup_fault_table":
        keys = ("symptom_id", "step", "cause", "level", "wp", "page")
        return [{"source": FAULT_TABLE} | {key: step[key] for key in keys} for step in result]
    if tool_name == "query_incidents":
        keys = ("incident_id", "date", "symptom_id", "step", "cause", "action", "wo_id", "resolved")
        return [
            {"source": INCIDENTS, "asset_id": incident["asset_id"]}
            | {key: incident[key] for key in keys}
            for incident in result
        ]
    if tool_name == "asset_stats":
        window = {"window_days": args.get("window_days")}
        return [{"source": STATS, "asset_id": args.get("asset_id"), **window, **result}]
    return []


def history_signals(evidence: list[dict], symptom_id: int, steps: list[dict]) -> list[str]:
    """State in plain words what the history says about the causes of this symptom.

    Two signals: an open incident whose cause is a cause of this symptom, and a
    corrective action repeated for this symptom although the symptom came back. The
    second one only states the facts: DIAGNOSE_PROMPT says how to weigh it.

    Args:
        evidence: Evidence records gathered so far.
        symptom_id: The malfunction being diagnosed.
        steps: Its fault-table steps (lookup_fault_table).

    Returns:
        Sentences for the LLM; empty when the history says nothing about this symptom.
    """
    step_of_cause = {step["cause"]: step["step"] for step in steps}
    signals = []
    for stats in (e for e in evidence if e["source"] == STATS):
        for incident in stats.get("open_incidents", []):
            if incident["cause"] in step_of_cause:
                signals.append(
                    f"Open incident {incident['wo_id']} ({incident['date']}): "
                    f"'{incident['cause']}' was found and not fixed (\"{incident['action']}\"). "
                    f"It is the cause of step {step_of_cause[incident['cause']]}."
                )
    dates_by_action = defaultdict(set)
    for incident in (e for e in evidence if e["source"] == INCIDENTS):
        if incident["symptom_id"] == symptom_id:
            dates_by_action[(incident["action"], incident["cause"])].add(incident["date"])
    for (action, cause), dates in sorted(dates_by_action.items()):
        if len(dates) >= REPEATED_ACTION_MIN:
            signals.append(
                f"'{action}' was done {len(dates)} times for this symptom "
                f"({', '.join(sorted(dates))}), each time for '{cause}' (step "
                f"{step_of_cause.get(cause, '?')}), and the symptom came back."
            )
    return signals


def sources(evidence: list[dict]) -> list[str]:
    """List the distinct sources to cite: manual pages, incidents, statistics, open orders."""
    cited: list[str] = []
    for record in evidence:
        if record["source"] == MANUAL:
            pages = ", ".join(str(page) for page in record["pages"])
            cited.append(f"WP {record['wp']} p. {pages} ({record['wp_title']})")
        elif record["source"] == INCIDENTS:
            cited.append(f"{record['incident_id']} ({record['date']}, {record['cause']})")
        elif record["source"] == STATS:
            window = record.get("window_days")
            days = f", last {window} days" if window else ""
            cited.append(f"failure statistics of {record['asset_id']} (asset_stats{days})")
            cited += [f"open {i['wo_id']} ({i['cause']})" for i in record["open_incidents"]]
    return list(dict.fromkeys(cited))
