"""Structured data tools for the Industrial Maintenance Assistant (Person 2).

All functions read from local CSV / SQLite sources under ``data/processed/``
and return plain Python data structures.

Uses config.* for paths and store.load_*() for cached pandas DataFrames.
All dates are compared against config.AS_OF_DATE so results are reproducible.
"""

from __future__ import annotations

import re
import sqlite3
from datetime import date, datetime
from functools import lru_cache
from typing import Any

import numpy as np
import config
from data_tools.store import connect_incidents, load_assets, load_faults, load_inventory


def _parse_page(v: Any) -> int:
    """Extract first integer from a page value that may be '9-4' or '9'."""
    if v is None:
        return 0
    s = str(v).strip()
    m = re.search(r"\d+", s)
    return int(m.group()) if m else 0


def _parse_date(value: str | None) -> date | None:
    if not value:
        return None
    for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%d-%m-%Y"):
        try:
            return datetime.strptime(value.strip(), fmt).date()
        except ValueError:
            continue
    return None


def _split_parts(v: Any) -> list[str]:
    """Split a parts string like 'a; b; c' into a list, ignoring empties."""
    if v is None:
        return []
    return [p.strip() for p in str(v).split(";") if p.strip()]


# ---------------------------------------------------------------------------
# Symptom index with embeddings (cached once per process)
# ---------------------------------------------------------------------------
@lru_cache(maxsize=1)
def _symptom_index():
    f = load_faults().drop_duplicates("symptom_id").sort_values("symptom_id")
    titles = [str(t) for t in f["symptom"].tolist()]
    ids = [int(i) for i in f["symptom_id"].tolist()]
    from knowledge.index import embedder
    emb = embedder().embed_documents(
        [config.EMBED_DOCUMENT_PREFIX + t for t in titles]
    )
    mat = np.array(emb)
    mat = mat / np.linalg.norm(mat, axis=1, keepdims=True)
    return ids, titles, mat


def match_symptom(text: str, k: int = 3) -> list[dict]:
    """-> [{symptom_id, symptom, similarity}] best first, [] if not in the manual.

    Uses embeddings with the search_query prefix, threshold from config.
    Returns only candidates above SYMPTOM_MATCH_THRESHOLD.
    """
    if not text.strip():
        return []

    ids, titles, mat = _symptom_index()
    from knowledge.index import embedder
    q = np.array(embedder().embed_query(config.EMBED_QUERY_PREFIX + text))
    q = q / np.linalg.norm(q)
    sims = mat @ q
    top = np.argsort(-sims)[:k]

    if sims[top[0]] < config.SYMPTOM_MATCH_THRESHOLD:
        return []

    return [
        {"symptom_id": int(ids[i]), "symptom": titles[i], "similarity": round(float(sims[i]), 4)}
        for i in top
    ]


# ---------------------------------------------------------------------------
# get_asset
# ---------------------------------------------------------------------------
def get_asset(asset_id: str) -> dict | None:
    """Look up an asset by id from ``assets.csv``.

    Raises ValueError if the asset_id is unknown.
    """
    assets = load_assets()
    for _, row in assets.iterrows():
        if str(row["asset_id"]) == asset_id:
            return {
                "asset_id": str(row["asset_id"]),
                "model": str(row["model"]),
                "location": str(row["location"]),
                "operating_hours": int(row["operating_hours"]),
                "in_service_date": str(row["in_service_date"]),
            }
    raise ValueError(f"Unknown asset_id '{asset_id}'. Valid ids: GEN-01 … GEN-06")


# ---------------------------------------------------------------------------
# lookup_fault_table
# ---------------------------------------------------------------------------
def lookup_fault_table(
    symptom_id: int | None = None,
    symptom: str | None = None,
) -> list[dict]:
    """-> [{symptom_id, symptom, step, test_or_inspection, corrective_action, cause, parts, wp, page}]

    Look up fault-table rows by symptom_id.  page is an integer, parts is a list.
    """
    if symptom_id is None and symptom is None:
        raise ValueError("lookup_fault_table requires symptom_id or symptom")

    faults = load_faults()
    results: list[dict] = []

    if symptom_id is not None:
        for _, row in faults.iterrows():
            if int(row["symptom_id"]) == symptom_id:
                results.append(
                    {
                        "symptom_id": int(row["symptom_id"]),
                        "symptom": str(row["symptom"]),
                        "step": int(row["step"]),
                        "test_or_inspection": str(row["test_or_inspection"]),
                        "corrective_action": str(row["corrective_action"]),
                        "cause": str(row.get("cause", "")),
                        "parts": _split_parts(row.get("parts", "")),
                        "wp": str(row["wp"]),
                        "page": _parse_page(row.get("page", 0)),
                    }
                )
        return results

    if symptom is not None:
        seen_ids: set[int] = set()
        for _, row in faults.iterrows():
            sid = int(row["symptom_id"])
            if sid not in seen_ids:
                seen_ids.add(sid)
        for sid in sorted(seen_ids):
            for _, row in faults.iterrows():
                if int(row["symptom_id"]) == sid:
                    results.append(
                        {
                            "symptom_id": int(row["symptom_id"]),
                            "symptom": str(row["symptom"]),
                            "step": int(row["step"]),
                            "test_or_inspection": str(row["test_or_inspection"]),
                            "corrective_action": str(row["corrective_action"]),
                            "cause": str(row.get("cause", "")),
                            "parts": _split_parts(row.get("parts", "")),
                            "wp": str(row["wp"]),
                            "page": _parse_page(row.get("page", 0)),
                        }
                    )
        return results

    return results


# ---------------------------------------------------------------------------
# query_incidents
# ---------------------------------------------------------------------------
def query_incidents(
    asset_id: str,
    symptom_id: int | None = None,
    since: str | None = None,
    limit: int = 20,
) -> list[dict]:
    """Query incidents from the SQLite database (read-only via store.connect_incidents).

    limit is bounded to 1..100.
    """
    if not 1 <= limit <= 100:
        raise ValueError(f"limit must be between 1 and 100, got {limit}")

    conn = connect_incidents()
    try:
        conn.row_factory = sqlite3.Row
        cur = conn.cursor()
        sql = "SELECT * FROM incidents WHERE asset_id = ?"
        params: list[Any] = [asset_id]
        if symptom_id is not None:
            sql += " AND symptom_id = ?"
            params.append(symptom_id)
        if since is not None:
            sql += " AND date >= ?"
            params.append(since)
        sql += " ORDER BY date DESC LIMIT ?"
        params.append(limit)
        cur.execute(sql, params)
        rows = [dict(r) for r in cur.fetchall()]
        return rows
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# asset_stats
# ---------------------------------------------------------------------------
def asset_stats(asset_id: str, window_days: int = 365) -> dict:
    """-> {failures_last_window, failures_by_symptom, mtbf_days, mttr_hours,
           last_intervention, repeat_failure, open_incidents}

    Computes statistics for an asset from incident history.
    All dates compared against config.AS_OF_DATE for reproducibility.
    """
    get_asset(asset_id)  # validates

    conn = connect_incidents()
    try:
        conn.row_factory = sqlite3.Row
        cur = conn.cursor()
        cur.execute(
            "SELECT * FROM incidents WHERE asset_id = ? ORDER BY date",
            (asset_id,),
        )
        rows = [dict(r) for r in cur.fetchall()]
    finally:
        conn.close()

    import statistics

    as_of = config.AS_OF_DATE
    window_start = date.fromordinal(as_of.toordinal() - window_days + 1)

    parsed: list[dict] = []
    for row in rows:
        dt = _parse_date(row.get("date", ""))
        if dt is None:
            continue
        parsed.append({**row, "_dt": dt})

    in_window = [r for r in parsed if r["_dt"] >= window_start]
    failures_last_window = len(
        [r for r in in_window if r.get("type", "").lower() == "corrective"]
    )

    failures_by_symptom: dict[str, int] = {}
    for r in in_window:
        if r.get("type", "").lower() == "corrective":
            sid = str(r.get("symptom_id", "unknown"))
            failures_by_symptom[sid] = failures_by_symptom.get(sid, 0) + 1

    corrective_dates = sorted(
        [r["_dt"] for r in parsed if r.get("type", "").lower() == "corrective"]
    )
    if len(corrective_dates) >= 2:
        gaps = [
            (corrective_dates[i + 1] - corrective_dates[i]).total_seconds() / 86400.0
            for i in range(len(corrective_dates) - 1)
        ]
        mtbf_days = statistics.mean(gaps)
    else:
        mtbf_days = 0.0

    downtimes = [
        float(r.get("downtime_h", 0) or 0)
        for r in parsed
        if r.get("type", "").lower() == "corrective"
    ]
    mttr_hours = statistics.mean(downtimes) if downtimes else 0.0

    if parsed:
        last = max(parsed, key=lambda r: r["_dt"])
        last_intervention = last["date"]
    else:
        last_intervention = None

    # repeat_failure uses REPEAT_FAILURE_DAYS, same symptom
    repeat_window_start = date.fromordinal(
        as_of.toordinal() - config.REPEAT_FAILURE_DAYS + 1
    )
    symptom_counts: dict[str, int] = {}
    for r in parsed:
        if (
            r.get("type", "").lower() == "corrective"
            and r["_dt"] >= repeat_window_start
        ):
            sid = str(r.get("symptom_id", "unknown"))
            symptom_counts[sid] = symptom_counts.get(sid, 0) + 1
    repeat_failure = any(c >= 2 for c in symptom_counts.values())

    # open_incidents: unresolved records of any date
    open_incidents = [
        {
            "date": r.get("date"),
            "symptom": r.get("symptom_text"),
            "cause": r.get("cause"),
            "action": r.get("action"),
            "wo_id": r.get("wo_id"),
        }
        for r in parsed
        if r.get("resolved") in (0, "0", False)
    ]

    return {
        "failures_last_window": failures_last_window,
        "failures_by_symptom": failures_by_symptom,
        "mtbf_days": round(mtbf_days, 2),
        "mttr_hours": round(mttr_hours, 2),
        "last_intervention": last_intervention,
        "repeat_failure": repeat_failure,
        "open_incidents": open_incidents,
    }


# ---------------------------------------------------------------------------
# check_parts
# ---------------------------------------------------------------------------
def check_parts(parts: list[str]) -> list[dict]:
    """-> [{item, in_stock, quantity, lead_time_days}]

    Looks up each part name in ``inventory.csv``.
    Exact match first, then substring match. in_stock = quantity > 0.
    Ignores empty strings.
    """
    inventory = load_inventory()
    results: list[dict] = []
    for part in parts:
        if not part or not part.strip():
            continue
        matched = False
        # Exact match first
        for _, row in inventory.iterrows():
            if str(row["item"]).lower() == part.strip().lower():
                results.append(
                    {
                        "item": str(row["item"]),
                        "in_stock": int(row["quantity"]) > 0,
                        "quantity": int(row["quantity"]),
                        "lead_time_days": int(row["lead_time_days"]),
                    }
                )
                matched = True
                break
        if matched:
            continue
        # Substring match fallback
        for _, row in inventory.iterrows():
            if part.strip().lower() in str(row["item"]).lower():
                results.append(
                    {
                        "item": str(row["item"]),
                        "in_stock": int(row["quantity"]) > 0,
                        "quantity": int(row["quantity"]),
                        "lead_time_days": int(row["lead_time_days"]),
                    }
                )
                matched = True
                break
        if not matched:
            results.append(
                {
                    "item": part.strip(),
                    "in_stock": False,
                    "quantity": 0,
                    "lead_time_days": -1,
                }
            )
    return results
