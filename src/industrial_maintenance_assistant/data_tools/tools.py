"""Contract functions of the structured data layer (docs/Project_Definition.md §6.1).

lookup_fault_table, query_incidents and asset_stats are LLM tools of diagnose_agent;
check_parts is called by the executor node; match_symptom and get_asset by intake.
"""

from typing import TypedDict


class Asset(TypedDict):
    """One generator of the fleet (a row of assets.csv). Dates are YYYY-MM-DD."""

    asset_id: str
    model: str
    location: str
    in_service_date: str
    operating_hours: int


class FaultStep(TypedDict):
    """One test/inspection step of the troubleshooting procedures (a row of faults.csv)."""

    symptom_id: int
    symptom: str
    step: int
    test_or_inspection: str
    corrective_action: str
    cause: str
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


class AssetStats(TypedDict):
    """Failure statistics of one machine over a look-back window.

    failures_by_symptom maps the manual's symptom text to its number of corrective
    incidents in the window. last_intervention.symptom is None for a preventive record.
    """

    failures_last_window: int
    failures_by_symptom: dict[str, int]
    mtbf_days: float | None
    mttr_hours: float | None
    last_intervention: LastIntervention | None
    repeat_failure: bool


class PartAvailability(TypedDict):
    """Stock of one requested item. None means unknown item; quantity 0 means no stock."""

    item: str
    in_stock: bool
    quantity: int | None
    lead_time_days: int | None


def match_symptom(text: str) -> tuple[int | None, float]:
    """Map a free-text symptom to one of the 19 malfunctions of the manual.

    Compares the embedding of the text with a description of each malfunction
    (cosine similarity).

    Args:
        text: Symptom as written by the technician.

    Returns:
        (symptom_id, similarity). symptom_id is None when the best similarity is
        below config.SYMPTOM_MATCH_THRESHOLD.
    """
    # TODO(phase 4): replace stub
    return 11, 0.78


def get_asset(asset_id: str) -> Asset | None:
    """Look up one generator of the fleet.

    Accepts loose spellings of the id, such as "gen3", "GEN 3" or "gen-03".

    Args:
        asset_id: Machine id.

    Returns:
        Dict with asset_id, model, location, in_service_date and operating_hours,
        or None if the machine is not in the fleet.
    """
    # TODO(phase 4): replace stub
    return {
        "asset_id": "GEN-03",
        "model": "MEP-803A",
        "location": "Site B, generator shelter 1",
        "in_service_date": "2019-04-15",
        "operating_hours": 6120,
    }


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
        corrective_action, cause (short name), wp and page. Empty list if the
        description matches no malfunction.

    Raises:
        ValueError: If neither argument is given, or symptom_id is outside 1..19.
    """
    # TODO(phase 4): replace stub
    title = "COOLANT TEMPERATURE indicator indicates engine overheating."
    steps = [
        (
            "Check for generator set overload by checking the ammeter (PERCENT RATED "
            "CURRENT) on the control panel assembly, refer to WP 0004, Table 1.",
            "If unable to adjust, notify next higher maintenance level.",
            "Generator set overload",
        ),
        (
            "Check coolant level.",
            "If low, add coolant, refer to WP 0015, Servicing. If full, go to Step 3.",
            "Low coolant level",
        ),
        (
            "Check for low lubrication oil level.",
            "If necessary add oil, refer to LO 9-6115-642-12. If full, go to Step 4.",
            "Low oil level",
        ),
        (
            "Check for obstruction in air intake system.",
            "If obstructions are found, remove debris. If no obstructions are found, go to Step 5.",
            "Air intake obstruction",
        ),
        (
            "Check for loose fan belt.",
            "If loose, notify next higher maintenance level.",
            "Loose fan belt",
        ),
    ]
    return [
        {
            "symptom_id": 11,
            "symptom": title,
            "step": number,
            "test_or_inspection": test,
            "corrective_action": action,
            "cause": cause,
            "wp": "0009",
            "page": 77,
        }
        for number, (test, action, cause) in enumerate(steps, start=1)
    ]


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
    # TODO(phase 7): replace stub
    return [
        {
            "incident_id": "INC-0191",
            "date": "2026-10-21",
            "asset_id": "GEN-03",
            "type": "corrective",
            "symptom_id": 11,
            "step": 2,
            "symptom_text": "Temperature warning light came on after about two hours under load.",
            "cause": "Low coolant level",
            "action": "Coolant topped up",
            "parts_used": "Antifreeze (MIL-A-46153)",
            "downtime_h": 1.0,
            "technician": "T2",
            "wo_id": "WO-0191",
            "resolved": True,
        },
        {
            "incident_id": "INC-0183",
            "date": "2026-09-16",
            "asset_id": "GEN-03",
            "type": "corrective",
            "symptom_id": 12,
            "step": 2,
            "symptom_text": "Battery charge ammeter reads close to zero while running.",
            "cause": "Loose fan belt",
            "action": "Fan belt worn, replacement requested",
            "parts_used": "",
            "downtime_h": 4.5,
            "technician": "T3",
            "wo_id": "WO-0183",
            "resolved": False,
        },
    ][:limit]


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
        (date, type, symptom, cause, action, wo_id, resolved) and repeat_failure.

    Raises:
        ValueError: If asset_id is unknown or window_days is outside 1..1095.
    """
    # TODO(phase 7): replace stub
    return {
        "failures_last_window": 6,
        "failures_by_symptom": {
            "COOLANT TEMPERATURE indicator indicates engine overheating.": 3,
            "BATTERY CHARGE ammeter shows low or no charge.": 2,
            "AC voltmeter (VOLTS AC) indicates low voltage.": 1,
        },
        "mtbf_days": 54.2,
        "mttr_hours": 2.1,
        "last_intervention": {
            "date": "2026-10-21",
            "type": "corrective",
            "symptom": "COOLANT TEMPERATURE indicator indicates engine overheating.",
            "cause": "Low coolant level",
            "action": "Coolant topped up",
            "wo_id": "WO-0191",
            "resolved": True,
        },
        "repeat_failure": True,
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
    # TODO(phase 4): replace stub
    return [{"item": part, "in_stock": True, "quantity": 6, "lead_time_days": 2} for part in parts]
