"""Contract functions of the structured data layer (docs/Project_Definition.md §6.1).

lookup_fault_table, query_incidents and asset_stats are LLM tools of diagnose_agent;
check_parts is called by the executor node; match_symptom and get_asset by intake.
"""

import difflib
import re
import sqlite3
from contextlib import closing
from datetime import date, timedelta
from functools import lru_cache
from typing import TypedDict

import numpy as np
import pandas as pd
from langchain_ollama import OllamaEmbeddings

from industrial_maintenance_assistant import config
from industrial_maintenance_assistant.data_tools.database import INCIDENT_COLUMNS
from industrial_maintenance_assistant.data_tools.store import (
    connect_incidents,
    load_assets,
    load_faults,
    load_inventory,
)

ASSET_KEYS = ["asset_id", "model", "location", "in_service_date", "operating_hours"]
FAULT_STEP_KEYS = [
    "symptom_id",
    "symptom",
    "step",
    "test_or_inspection",
    "corrective_action",
    "cause",
    "parts",
    "level",
    "wp",
    "page",
]
PART_SEPARATOR = "; "
SIMILARITY_DECIMALS = 4
MAX_INCIDENTS = 100
MAX_WINDOW_DAYS = 1095
_ISO_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
# Optional filters are NULL-safe placeholders: the SQL text never contains user input.
_INCIDENTS_QUERY = f"""
    SELECT {", ".join(INCIDENT_COLUMNS)} FROM incidents
    WHERE asset_id = ?
      AND (? IS NULL OR symptom_id = ?)
      AND (? IS NULL OR date >= ?)
    ORDER BY date DESC, incident_id DESC
    LIMIT ?
"""
# difflib ratio needed to accept a misspelt part name ("air cleaner elemnt").
PART_MATCH_CUTOFF = 0.6

_NUMBER_WORDS = {
    word: n
    for n, word in enumerate(
        ["one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten"], 1
    )
}
_ORDINAL_WORDS = {
    word: n
    for n, word in enumerate(
        ["first", "second", "third", "fourth", "fifth", "sixth"]
        + ["seventh", "eighth", "ninth", "tenth"],
        1,
    )
}
_GEN = r"gen(?:erator|[\s_-]*set)?"
# "gen3", "GEN-03", "generator 3", "genset #3", "gen three"
_ASSET_BY_NUMBER = re.compile(rf"{_GEN}[\s_#-]*(\d+|{'|'.join(_NUMBER_WORDS)})")
# "third generator", "the 3rd gen"
_ASSET_BY_ORDINAL = re.compile(
    rf"(?:the\s+)?(\d+(?:st|nd|rd|th)|{'|'.join(_ORDINAL_WORDS)})[\s_-]*{_GEN}"
)


class Asset(TypedDict):
    """One generator of the fleet (a row of assets.csv). Dates are YYYY-MM-DD."""

    asset_id: str
    model: str
    location: str
    in_service_date: str
    operating_hours: int


class FaultStep(TypedDict):
    """One test/inspection step of the troubleshooting procedures (a row of faults.csv).

    parts lists the inventory items the step usually consumes (empty if none).
    level is "operator" when the operator does the corrective action, or "next_higher"
    when it must be reported to the next higher maintenance level.
    """

    symptom_id: int
    symptom: str
    step: int
    test_or_inspection: str
    corrective_action: str
    cause: str
    parts: list[str]
    level: str
    wp: str
    page: int


class Incident(TypedDict):
    """One record of the incident log.

    type is "corrective" or "preventive"; symptom_id and step are None for preventive
    records. parts_used lists inventory items separated by "; " (empty if none).
    """

    incident_id: str
    date: str
    asset_id: str
    type: str
    symptom_id: int | None
    step: int | None
    symptom_text: str
    cause: str
    action: str
    parts_used: str
    downtime_h: float
    technician: str
    wo_id: str
    resolved: bool


class LastIntervention(TypedDict):
    """Most recent record of a machine, as reported by asset_stats.

    symptom is the manual's symptom name, or None for a preventive record.
    """

    date: str
    type: str
    symptom: str | None
    cause: str
    action: str
    wo_id: str
    resolved: bool


class OpenIncident(TypedDict):
    """An intervention that found a problem and left it unresolved (resolved is False)."""

    date: str
    symptom: str | None
    cause: str
    action: str
    wo_id: str


class AssetStats(TypedDict):
    """Failure statistics of one machine over a look-back window.

    failures_by_symptom maps the manual's symptom text to its number of corrective
    incidents in the window. last_intervention.symptom is None for a preventive record.
    open_incidents lists every unresolved record of the machine, whatever its date,
    newest first.
    """

    failures_last_window: int
    failures_by_symptom: dict[str, int]
    mtbf_days: float | None
    mttr_hours: float | None
    last_intervention: LastIntervention | None
    repeat_failure: bool
    open_incidents: list[OpenIncident]


class SymptomCandidate(TypedDict):
    """One malfunction of the manual proposed for a symptom description, with its score."""

    symptom_id: int
    symptom: str
    similarity: float


class PartAvailability(TypedDict):
    """Stock of one requested item. None means unknown item; quantity 0 means no stock."""

    item: str
    in_stock: bool
    quantity: int | None
    lead_time_days: int | None


def match_symptom(text: str, k: int = config.SYMPTOM_CANDIDATES) -> list[SymptomCandidate]:
    """Propose the malfunctions of the manual that best match a free-text symptom.

    First layer of the intake node: it gives the candidates, and the intake LLM picks
    one of them (or none) by reading the technician's sentence. The top 3 contained
    the right malfunction for all 43 calibration sentences, the top 1 for 36.

    Args:
        text: Symptom as written by the technician.
        k: Number of candidates to return.

    Returns:
        Up to k candidates (symptom_id, symptom title, similarity), best first.
        Empty when the text is blank or when even the best similarity is below
        config.SYMPTOM_MATCH_THRESHOLD: the symptom is not in the manual.

    Raises:
        ValueError: If k is smaller than 1.
    """
    if k < 1:
        raise ValueError(f"k must be at least 1, got {k}.")
    ranked = rank_symptoms(text)
    if not ranked or ranked[0]["similarity"] < config.SYMPTOM_MATCH_THRESHOLD:
        return []
    return ranked[:k]


def rank_symptoms(text: str) -> list[SymptomCandidate]:
    """Rank the 19 malfunctions by cosine similarity with a symptom description.

    No threshold is applied; match_symptom and the calibration script build on it.

    Args:
        text: Symptom as written by the technician.

    Returns:
        All malfunctions, best first; empty if text is blank.
    """
    if not text.strip():
        return []
    symptom_ids, titles, matrix = _symptom_matrix()
    query = np.array(_embedder().embed_query(config.EMBED_QUERY_PREFIX + text))
    # Rows of the matrix have unit length, so the dot product is the cosine similarity.
    similarities = matrix @ (query / np.linalg.norm(query))
    order = np.argsort(-similarities, kind="stable")
    return [
        {
            "symptom_id": symptom_ids[i],
            "symptom": titles[i],
            "similarity": round(float(similarities[i]), SIMILARITY_DECIMALS),
        }
        for i in order
    ]


def get_asset(asset_id: str) -> Asset | None:
    """Look up one generator of the fleet.

    Accepts loose spellings of the id: "GEN-03", "gen3", "generator 3", "genset #3",
    "gen three", "third generator" or "3rd gen".

    Args:
        asset_id: Machine id, as written by the technician or extracted by intake.

    Returns:
        Dict with asset_id, model, location, in_service_date and operating_hours,
        or None if the machine is not in the fleet.
    """
    number = _asset_number(asset_id)
    if number is None:
        return None
    assets = load_assets()
    rows = assets[assets["asset_id"] == f"GEN-{number:02d}"]
    return _records(rows, ASSET_KEYS)[0] if not rows.empty else None


def lookup_fault_table(
    symptom_id: int | None = None, symptom: str | None = None
) -> list[FaultStep]:
    """Get the manual's troubleshooting steps for one of the 19 malfunctions.

    Use it once the symptom is known, to list the checks to perform in order and the
    cause each check detects. Give symptom_id if known, otherwise a symptom description.

    Args:
        symptom_id: Malfunction number from the troubleshooting index (WP 0008), 1 to 19.
        symptom: Free-text symptom, used only when symptom_id is not given.

    Returns:
        Steps in order. Each has symptom_id, symptom, step, test_or_inspection,
        corrective_action, cause (short name), parts (inventory items the step
        usually consumes; pass them to check_parts), level ("operator" or
        "next_higher": who does the corrective action), wp and page. Empty list if
        the description matches no malfunction.

    Raises:
        ValueError: If neither argument is given, or symptom_id is outside 1..19.
    """
    if symptom_id is None and symptom is None:
        raise ValueError("Give symptom_id (1 to 19) or a symptom description.")
    if symptom_id is None:
        candidates = match_symptom(symptom or "", k=1)
        if not candidates:
            return []
        symptom_id = candidates[0]["symptom_id"]
    faults = load_faults()
    first, last = int(faults["symptom_id"].min()), int(faults["symptom_id"].max())
    if not first <= symptom_id <= last:
        raise ValueError(
            f"Unknown symptom_id {symptom_id}. Valid ids: {first} to {last} "
            "(troubleshooting index, WP 0008)."
        )
    rows = faults[faults["symptom_id"] == symptom_id].sort_values("step")
    steps = _records(rows, FAULT_STEP_KEYS)
    for step in steps:
        step["parts"] = step["parts"].split(PART_SEPARATOR) if step["parts"] else []
    return steps


def query_incidents(
    asset_id: str, symptom_id: int | None = None, since: str | None = None, limit: int = 20
) -> list[Incident]:
    """List past incidents of one generator, newest first.

    Use it to see what already failed on this machine, how it was fixed and whether
    the same symptom keeps coming back.

    Args:
        asset_id: Machine id, e.g. "GEN-03".
        symptom_id: Keep only incidents of this malfunction number (1 to 19).
        since: Keep only incidents on or after this date, as "YYYY-MM-DD".
        limit: Maximum number of incidents to return, from 1 to 100.

    Returns:
        Incidents with incident_id, date, asset_id, type ("corrective" or "preventive"),
        symptom_id, step, symptom_text, cause, action, parts_used, downtime_h,
        technician, wo_id and resolved. Empty list if none match.

    Raises:
        ValueError: If asset_id is unknown, since is not YYYY-MM-DD or limit is outside 1..100.
    """
    asset = _known_asset(asset_id)
    if since is not None:
        _parse_date(since, "since")
    if not 1 <= limit <= MAX_INCIDENTS:
        raise ValueError(f"limit must be between 1 and {MAX_INCIDENTS}, got {limit}.")
    params = (asset, symptom_id, symptom_id, since, since, limit)
    with closing(connect_incidents()) as connection:
        connection.row_factory = sqlite3.Row
        rows = connection.execute(_INCIDENTS_QUERY, params).fetchall()
    return [{**dict(row), "resolved": bool(row["resolved"])} for row in rows]


def asset_stats(asset_id: str, window_days: int = 365) -> AssetStats:
    """Summarise the failure history of one generator.

    Use it to check whether a symptom is recurrent and how reliable the machine is,
    before ranking causes. Counts cover the window_days before config.AS_OF_DATE.

    Args:
        asset_id: Machine id, e.g. "GEN-03".
        window_days: Size of the look-back window, in days, from 1 to 1095.

    Returns:
        Dict with failures_last_window, failures_by_symptom ({symptom: count}),
        mtbf_days, mttr_hours (null if not enough failures), last_intervention
        (date, type, symptom, cause, action, wo_id, resolved), repeat_failure and
        open_incidents (unresolved problems of any date: date, symptom, cause,
        action, wo_id; check them, they may explain the current symptom).

    Raises:
        ValueError: If asset_id is unknown or window_days is outside 1..1095.
    """
    asset = _known_asset(asset_id)
    if not 1 <= window_days <= MAX_WINDOW_DAYS:
        raise ValueError(f"window_days must be between 1 and {MAX_WINDOW_DAYS}, got {window_days}.")
    history = _history(asset)
    start = pd.Timestamp(config.AS_OF_DATE - timedelta(days=window_days))
    window = history[(history["day"] >= start) & (history["type"] == "corrective")]
    titles = load_faults().groupby("symptom_id")["symptom"].first()
    counts = window.groupby("symptom_id").size().reset_index(name="n")
    counts = counts.sort_values(["n", "symptom_id"], ascending=[False, True])
    gaps = window["day"].sort_values().diff().dt.days.dropna()
    return {
        "failures_last_window": len(window),
        "failures_by_symptom": {
            titles[int(row.symptom_id)]: int(row.n) for row in counts.itertuples()
        },
        "mtbf_days": round(float(gaps.mean()), 1) if len(gaps) else None,
        "mttr_hours": round(float(window["downtime_h"].mean()), 1) if len(window) else None,
        "last_intervention": _last_intervention(history, titles),
        "repeat_failure": _has_repeat_failure(window),
        "open_incidents": _open_incidents(history, titles),
    }


def check_parts(parts: list[str]) -> list[PartAvailability]:
    """Check stock and lead time of the parts or consumables a repair needs.

    Use it before planning a step that consumes parts, to know whether they are
    available or must be ordered.

    Args:
        parts: Item names, e.g. ["antifreeze", "fan belt"].

    Returns:
        One entry per requested item, in the same order, with item (inventory name,
        or the name as given if unknown), in_stock, quantity and lead_time_days.
        quantity and lead_time_days are null for unknown items; quantity 0 means
        out of stock.
    """
    inventory = load_inventory().set_index("item")
    items = list(inventory.index)
    result: list[PartAvailability] = []
    for part in parts:
        item = _find_item(part, items)
        if item is None:
            result.append(
                {"item": part, "in_stock": False, "quantity": None, "lead_time_days": None}
            )
            continue
        quantity = int(inventory.at[item, "quantity"])
        lead_time = int(inventory.at[item, "lead_time_days"])
        result.append(
            {
                "item": item,
                "in_stock": quantity > 0,
                "quantity": quantity,
                "lead_time_days": lead_time,
            }
        )
    return result


def _records(rows: pd.DataFrame, keys: list[str]) -> list:
    """Convert DataFrame rows to plain dicts with only the given keys (JSON-safe types)."""
    return rows[keys].to_dict(orient="records")


@lru_cache(maxsize=1)
def _embedder() -> OllamaEmbeddings:
    """Return the Ollama embedding client, created once (lru_cache)."""
    return OllamaEmbeddings(model=config.EMBED_MODEL, base_url=config.OLLAMA_BASE_URL)


@lru_cache(maxsize=1)
def _symptom_matrix() -> tuple[list[int], list[str], np.ndarray]:
    """Embed the title of each malfunction once per process (lru_cache).

    Only the title: adding the test texts diluted it and tied overheating (11) with
    "cranks but fails to start" (2) in the Phase 4 calibration.

    Returns:
        The symptom ids, their titles and a matrix with one unit-length row per title.
    """
    titles = load_faults().groupby("symptom_id", sort=True)["symptom"].first()
    vectors = np.array(
        _embedder().embed_documents([config.EMBED_DOCUMENT_PREFIX + title for title in titles])
    )
    unit_rows = vectors / np.linalg.norm(vectors, axis=1, keepdims=True)
    return [int(i) for i in titles.index], list(titles), unit_rows


def _asset_number(text: str) -> int | None:
    """Read the machine number from "gen3", "generator three", "third genset", etc."""
    cleaned = text.strip().lower()
    if match := _ASSET_BY_NUMBER.fullmatch(cleaned):
        token = match.group(1)
        return int(token) if token.isdigit() else _NUMBER_WORDS[token]
    if match := _ASSET_BY_ORDINAL.fullmatch(cleaned):
        token = match.group(1)
        return int(token[:-2]) if token[0].isdigit() else _ORDINAL_WORDS[token]
    return None


def _find_item(name: str, items: list[str]) -> str | None:
    """Find an inventory item: exact (case-insensitive), then substring, then close spelling.

    When several items contain the name, the first in inventory order is returned.
    """
    wanted = name.strip().lower()
    if not wanted:
        return None
    lowered = [item.lower() for item in items]
    if wanted in lowered:
        return items[lowered.index(wanted)]
    for item, low in zip(items, lowered, strict=True):
        if wanted in low:
            return item
    close = difflib.get_close_matches(wanted, lowered, n=1, cutoff=PART_MATCH_CUTOFF)
    return items[lowered.index(close[0])] if close else None


def _known_asset(asset_id: str) -> str:
    """Return the canonical id of a fleet machine, or raise a ValueError listing the valid ids."""
    asset = get_asset(asset_id)
    if asset is None:
        valid = ", ".join(load_assets()["asset_id"])
        raise ValueError(f"Unknown asset_id {asset_id!r}. Valid ids: {valid}.")
    return asset["asset_id"]


def _parse_date(value: str, name: str) -> date:
    """Parse a YYYY-MM-DD date, or raise a ValueError naming the argument."""
    try:
        if _ISO_DATE.fullmatch(value):
            return date.fromisoformat(value)
    except ValueError:
        pass  # A well-shaped but impossible date, such as 2026-02-30: same message below.
    raise ValueError(f"{name} must be a date as YYYY-MM-DD, got {value!r}.")


def _history(asset_id: str) -> pd.DataFrame:
    """All records of one machine up to config.AS_OF_DATE, with a datetime column "day"."""
    query = "SELECT * FROM incidents WHERE asset_id = ? AND date <= ? ORDER BY date, incident_id"
    with closing(connect_incidents()) as connection:
        history = pd.read_sql_query(
            query, connection, params=(asset_id, config.AS_OF_DATE.isoformat())
        )
    return history.assign(day=pd.to_datetime(history["date"]))


def _last_intervention(history: pd.DataFrame, titles: pd.Series) -> LastIntervention | None:
    """The most recent record of any type, or None if the machine has no history."""
    if history.empty:
        return None
    last = history.iloc[-1]
    preventive = pd.isna(last["symptom_id"])
    return {
        "date": last["date"],
        "type": last["type"],
        "symptom": None if preventive else titles[int(last["symptom_id"])],
        "cause": last["cause"],
        "action": last["action"],
        "wo_id": last["wo_id"],
        "resolved": bool(last["resolved"]),
    }


def _open_incidents(history: pd.DataFrame, titles: pd.Series) -> list[OpenIncident]:
    """Unresolved records of the machine, newest first (not limited to the window)."""
    pending = history[history["resolved"] == 0].iloc[::-1]
    return [
        {
            "date": row.date,
            "symptom": None if pd.isna(row.symptom_id) else titles[int(row.symptom_id)],
            "cause": row.cause,
            "action": row.action,
            "wo_id": row.wo_id,
        }
        for row in pending.itertuples()
    ]


def _has_repeat_failure(window: pd.DataFrame) -> bool:
    """True if one symptom has two corrective incidents within REPEAT_FAILURE_DAYS."""
    for _, incidents in window.groupby("symptom_id"):
        gaps = incidents["day"].sort_values().diff().dt.days
        if (gaps <= config.REPEAT_FAILURE_DAYS).any():
            return True
    return False
