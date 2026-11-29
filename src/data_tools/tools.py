"""Structured data tools for the Industrial Maintenance Assistant (Person 2).

All functions read from local CSV / SQLite sources under ``data/processed/``
and return plain Python data structures.  No external dependencies beyond the
standard library are used so Person 3 can import these modules without
installing anything extra.
"""

from __future__ import annotations

import csv
import difflib
import re
import sqlite3
import statistics
from datetime import datetime, timedelta
from pathlib import Path
from functools import lru_cache
from typing import Any

# ---------------------------------------------------------------------------
# Path resolution
# ---------------------------------------------------------------------------
# this file: <root>/src/data_tools/tools.py
_PROJECT_ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = _PROJECT_ROOT / "data" / "processed"

FAULT_TABLE_PATH = DATA_DIR / "faults.csv"
ASSET_TABLE_PATH = DATA_DIR / "assets.csv"
INVENTORY_PATH = DATA_DIR / "inventory.csv"
INCIDENTS_CSV_PATH = DATA_DIR / "incidents.csv"
INCIDENTS_DB_PATH = DATA_DIR / "incidents.db"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _read_csv(path: Path) -> list[dict[str, str]]:
    """Read a CSV file into a list of dicts."""
    with path.open(newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def _load_faults() -> list[dict[str, str]]:
    return _read_csv(FAULT_TABLE_PATH)


def _load_assets() -> list[dict[str, str]]:
    return _read_csv(ASSET_TABLE_PATH)


def _load_inventory() -> list[dict[str, str]]:
    return _read_csv(INVENTORY_PATH)


def _similarity(a: str, b: str) -> float:
    """Return a 0..1 similarity score between two strings."""
    return difflib.SequenceMatcher(None, a.lower(), b.lower()).ratio()


def _parse_date(value: str | None) -> datetime | None:
    if not value:
        return None
    for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%d-%m-%Y"):
        try:
            return datetime.strptime(value.strip(), fmt)
        except ValueError:
            continue
    return None


def _parse_page(v: Any) -> int:
    """Extract first integer from a page value that may be '9-4' or '9'."""
    if v is None:
        return 0
    s = str(v).strip()
    m = re.search(r"\d+", s)
    return int(m.group()) if m else 0


def _split_parts(v: Any) -> list[str]:
    """Split a parts string like 'a; b; c' into a list, ignoring empties."""
    if v is None:
        return []
    return [p.strip() for p in str(v).split(";") if p.strip()]


# ---------------------------------------------------------------------------
# match_symptom
# ---------------------------------------------------------------------------
def match_symptom(text: str, k: int = 3) -> list[dict]:
    """-> [{symptom_id, symptom, similarity}] best first, [] if not in the manual.

    Uses embeddings (embedder()) with the search_query prefix, threshold from config.
    Returns only candidates above SYMPTOM_MATCH_THRESHOLD.
    """
    if not text.strip():
        return []

    from knowledge.index import embedder
    import config
    import numpy as np

    @lru_cache(maxsize=1)
    def _symptom_index():
        faults = _load_faults()
        seen: dict[int, str] = {}
        for row in faults:
            sid = int(row["symptom_id"])
            if sid not in seen:
                seen[sid] = row["symptom"]
        titles = [seen[sid] for sid in sorted(seen)]
        ids = sorted(seen)
        emb = embedder().embed_documents(
            [config.EMBED_DOCUMENT_PREFIX + t for t in titles]
        )
        mat = np.array(emb)
        mat = mat / np.linalg.norm(mat, axis=1, keepdims=True)
        return ids, titles, mat

    ids, titles, mat = _symptom_index()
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


def rank_symptoms(text: str) -> list[dict]:
    """Rank all malfunctions by similarity to text (used by calibration script)."""
    return match_symptom(text, k=19)


# ---------------------------------------------------------------------------
# get_asset
# ---------------------------------------------------------------------------
def get_asset(asset_id: str) -> dict | None:
    """Look up an asset by id from ``assets.csv``.

    Accepts loose ids like "gen3", "third generator", "GEN-03", "3".
    Returns None if unknown.
    """
    assets = _load_assets()
    needle = asset_id.strip().lower()

    # Exact match first (GEN-03, gen3)
    for row in assets:
        if str(row["asset_id"]).lower() == needle:
            return {
                "asset_id": row["asset_id"],
                "model": row["model"],
                "location": row["location"],
                "operating_hours": int(row["operating_hours"]),
                "in_service_date": row["in_service_date"],
            }

    # Loose match: "third generator", "generator 3", "gen3"
    for row in assets:
        model = str(row["model"]).lower()
        aid = str(row["asset_id"]).lower()
        if needle in model or model in needle or needle.replace("gen", "") == aid.replace("gen", ""):
            return {
                "asset_id": row["asset_id"],
                "model": row["model"],
                "location": row["location"],
                "operating_hours": int(row["operating_hours"]),
                "in_service_date": row["in_service_date"],
            }

    return None


# ---------------------------------------------------------------------------
# lookup_fault_table
# ---------------------------------------------------------------------------
def lookup_fault_table(
    symptom_id: int | None = None,
    symptom: str | None = None,
) -> list[dict]:
    """-> [{symptom_id, symptom, step, test_or_inspection, corrective_action, wp, page}]

    Look up fault-table rows by symptom_id or by symptom text.  When
    ``symptom`` is given, fuzzy-matches against the symptom column.

    Raises ValueError if symptom_id is not in 1..19.
    """
    faults = _load_faults()

    if symptom_id is not None:
        if not 1 <= symptom_id <= 19:
            raise ValueError(f"symptom_id must be between 1 and 19, got {symptom_id}")
    results: list[dict] = []

    if symptom_id is not None:
        for row in faults:
            if int(row["symptom_id"]) == symptom_id:
                results.append(
                    {
                        "symptom_id": int(row["symptom_id"]),
                        "symptom": row["symptom"],
                        "step": int(row["step"]),
                        "test_or_inspection": row["test_or_inspection"],
                        "corrective_action": row["corrective_action"],
                        "wp": row["wp"],
                        "page": _parse_page(row.get("page", 0)),
                        "parts": _split_parts(row.get("parts", "")),
                    }
                )
        return results

    if symptom is not None:
        seen_ids: set[int] = set()
        for row in faults:
            score = _similarity(symptom, row["symptom"])
            if score >= 0.6:
                sid = int(row["symptom_id"])
                if sid not in seen_ids:
                    seen_ids.add(sid)
        for sid in sorted(seen_ids):
            for row in faults:
                if int(row["symptom_id"]) == sid:
                    results.append(
                        {
                            "symptom_id": int(row["symptom_id"]),
                            "symptom": row["symptom"],
                            "step": int(row["step"]),
                            "test_or_inspection": row["test_or_inspection"],
                            "corrective_action": row["corrective_action"],
                            "wp": row["wp"],
                            "page": _parse_page(row.get("page", 0)),
                            "parts": _split_parts(row.get("parts", "")),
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
    """Query incidents from the SQLite database."""
    if not INCIDENTS_DB_PATH.exists():
        # Fall back to CSV if the DB hasn't been built yet
        if not INCIDENTS_CSV_PATH.exists():
            return []
        rows = _read_csv(INCIDENTS_CSV_PATH)
    else:
        conn = sqlite3.connect(str(INCIDENTS_DB_PATH))
        conn.row_factory = sqlite3.Row
        try:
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
        finally:
            conn.close()
        return rows

    # CSV fallback path
    filtered: list[dict] = []
    since_dt = _parse_date(since) if since else None
    for row in rows:
        if row.get("asset_id") != asset_id:
            continue
        if symptom_id is not None and int(row.get("symptom_id", -1)) != symptom_id:
            continue
        if since_dt is not None:
            row_dt = _parse_date(row.get("date", ""))
            if row_dt is None or row_dt < since_dt:
                continue
        filtered.append(row)
    filtered.sort(key=lambda r: r.get("date", ""), reverse=True)
    return filtered[:limit]


# ---------------------------------------------------------------------------
# asset_stats
# ---------------------------------------------------------------------------
def asset_stats(asset_id: str, window_days: int = 365) -> dict:
    """-> {failures_last_window, failures_by_symptom, mtbf_days, mttr_hours,
           last_intervention, repeat_failure}

    Computes statistics for an asset from incident history.
    """
    faults = _load_faults()
    if INCIDENTS_DB_PATH.exists():
        conn = sqlite3.connect(str(INCIDENTS_DB_PATH))
        conn.row_factory = sqlite3.Row
        try:
            cur = conn.cursor()
            cur.execute(
                "SELECT * FROM incidents WHERE asset_id = ? ORDER BY date",
                (asset_id,),
            )
            rows = [dict(r) for r in cur.fetchall()]
        finally:
            conn.close()
    else:
        if not INCIDENTS_CSV_PATH.exists():
            return {
                "failures_last_window": 0,
                "failures_by_symptom": {},
                "mtbf_days": 0.0,
                "mttr_hours": 0.0,
                "last_intervention": None,
                "repeat_failure": False,
            }
        rows = _read_csv(INCIDENTS_CSV_PATH)
        rows = [r for r in rows if r.get("asset_id") == asset_id]

    now = datetime.now()
    window_start = now - timedelta(days=window_days)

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
    symptom_titles: dict[str, str] = {}
    for r in in_window:
        if r.get("type", "").lower() == "corrective":
            sid = r.get("symptom_id", "unknown")
            # Find title from faults.csv
            title = str(sid)
            for fr in faults:
                if int(fr["symptom_id"]) == int(sid):
                    title = fr["symptom"]
                    break
            symptom_titles[str(sid)] = title
            failures_by_symptom[title] = failures_by_symptom.get(title, 0) + 1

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
        mtbf_days = None

    downtimes = [
        float(r.get("downtime_h", 0) or 0)
        for r in parsed
        if r.get("type", "").lower() == "corrective"
    ]
    mttr_hours = statistics.mean(downtimes) if downtimes else 0.0

    if parsed:
        last = max(parsed, key=lambda r: r["_dt"])
        last_intervention = {
            "date": last["date"],
            "symptom": last.get("symptom_text"),
            "cause": last.get("cause"),
            "action": last.get("action"),
            "parts_used": last.get("parts_used"),
            "downtime_h": last.get("downtime_h"),
            "technician": last.get("technician"),
            "wo_id": last.get("wo_id"),
        }
    else:
        last_intervention = None

    symptom_counts: dict[str, int] = {}
    for r in in_window:
        if r.get("type", "").lower() == "corrective":
            sid = str(r.get("symptom_id", "unknown"))
            symptom_counts[sid] = symptom_counts.get(sid, 0) + 1
    repeat_failure = any(c >= 2 for c in symptom_counts.values())

    # open_incidents: unresolved records for this asset
    open_incidents = [
        {
            "date": r.get("date"),
            "symptom": r.get("symptom_text"),
            "cause": r.get("cause"),
            "action": r.get("action"),
            "wo_id": r.get("wo_id"),
        }
        for r in parsed
        if str(r.get("resolved", "")).lower() not in ("yes", "true", "1")
    ]

    return {
        "failures_last_window": failures_last_window,
        "failures_by_symptom": failures_by_symptom,
        "mtbf_days": mtbf_days,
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

    Looks up each part name in ``inventory.csv`` (case-insensitive,
    substring match on item name).
    """
    inventory = _load_inventory()
    results: list[dict] = []
    for part in parts:
        matched = False
        for row in inventory:
            if part.lower() in row["item"].lower():
                results.append(
                    {
                        "item": row["item"],
                        "in_stock": row["in_stock"].lower() == "yes",
                        "quantity": int(row["quantity"]),
                        "lead_time_days": int(row["lead_time_days"]),
                    }
                )
                matched = True
                break
        if not matched:
            results.append(
                {
                    "item": part,
                    "in_stock": False,
                    "quantity": None,
                    "lead_time_days": None,
                }
            )
    return results