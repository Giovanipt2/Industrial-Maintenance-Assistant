"""Generate the synthetic incident log of the fleet (incidents.csv) and build incidents.db.

Seeded: the same seed gives the same records. The planted patterns of
docs/PROJECT_DEFINITION.md §4 are inserted by rule. The symptom_text of each corrective
record is hand-written once in symptom_texts.csv (technician language, never the cause).
The log is validated before it is written: the script exits with 1 if a check fails.
"""

import argparse
import random
import re
import sys
from datetime import date, timedelta

import pandas as pd

from industrial_maintenance_assistant import config
from industrial_maintenance_assistant.data_tools.database import INCIDENT_COLUMNS, build_database
from industrial_maintenance_assistant.data_tools.store import (
    load_assets,
    load_faults,
    load_inventory,
)

START_DATE = date(2024, 12, 1)
AS_OF = config.AS_OF_DATE
DEFAULT_SEED = 42

# Total corrective incidents per machine, planted ones included; GEN-05 has its own rhythm.
CORRECTIVES_PER_ASSET = {"GEN-01": 15, "GEN-02": 15, "GEN-03": 15, "GEN-04": 6, "GEN-06": 1}
FREQUENT_ASSET = "GEN-05"
FREQUENT_INTERVAL_DAYS, FREQUENT_JITTER_DAYS = 21, 5
FREQUENT_SYMPTOMS, FREQUENT_FACTOR = (5, 6, 7, 9), 3

# 8 common symptoms share 70 % of the draws; winter triples battery and starting trouble.
COMMON_SYMPTOMS, COMMON_SHARE = (1, 2, 5, 6, 10, 11, 12, 14), 0.7
WINTER_MONTHS, WINTER_SYMPTOMS, WINTER_FACTOR = (12, 1, 2), (1, 2, 12), 3
# Their corrective action only says "go to Step 3": never the root cause (Phase 3 decision).
DIAGNOSTIC_ONLY = {(1, 2), (10, 2)}

PMCS_INTERVAL_DAYS, PMCS_JITTER_DAYS, PMCS_FIRST_MAX_DAYS = 91, 7, 30
PMCS_CAUSE, PMCS_ACTION, PMCS_TEXT = (
    "Scheduled PMCS",
    "Quarterly PMCS performed (WP 0011)",
    ("Quarterly PMCS"),
)
PMCS_OIL, PMCS_AIR_FILTER, AIR_FILTER_SHARE = (
    "Engine oil 15/40 (MIL-L-2104)",
    "Air cleaner element",
    0.5,
)

TECHNICIANS = ("T1", "T2", "T3", "T4")
DOWNTIME_HOURS = {"operator": (0.5, 3.0), "next_higher": (4.0, 24.0), "preventive": (1.0, 2.0)}
TEMPLATE = "Operator reports: {symptom}"
# A hand-written text must belong to the same record (the log is seeded, so ids are stable).
TEXT_KEYS = ["asset_id", "date", "symptom_id", "step"]
PART_SEPARATOR = "; "

# Planted patterns, in days before AS_OF.
DEMO_ASSET, OVERHEATING, OVERHEATING_DAYS = "GEN-03", (11, 2), (170, 110, 40)
BELT, BELT_DAYS, BELT_ACTION = (12, 2), 75, "Fan belt worn, replacement requested"
DEMO_WINDOW_DAYS, DEMO_EXCLUDED_CAUSE = 180, "Loose fan belt"
LINKED_ASSET, LINKED_FIRST, LINKED_SECOND_SYMPTOM = "GEN-01", (10, 1), 4
LINKED_DAYS, LINKED_GAP_DAYS, LINKED_GAP_JITTER = (400, 120), 14, 2
NEW_ASSET = "GEN-06"

STOPWORDS = {"and", "for", "not", "the", "with", "from", "set"}
SAMPLE_ROWS = 20

Fault = dict  # one row of faults.csv as a dict


def generate(seed: int) -> pd.DataFrame:
    """Generate the whole log: preventive records, planted patterns, random correctives."""
    rng = random.Random(seed)
    steps = {(int(f["symptom_id"]), int(f["step"])): f for f in _fault_rows()}
    in_service = {
        row.asset_id: date.fromisoformat(row.in_service_date) for row in load_assets().itertuples()
    }
    records = _preventive_records(in_service, rng) + _planted_records(steps, rng)
    records += _random_correctives(in_service, steps, records, rng)
    records.sort(key=lambda r: (r["date"], r["asset_id"], r["type"]))
    for number, record in enumerate(records, start=1):
        record["incident_id"], record["wo_id"] = f"INC-{number:04d}", f"WO-{number:04d}"
        record["date"] = record["date"].isoformat()
    log = pd.DataFrame(records, columns=INCIDENT_COLUMNS)
    return _apply_symptom_texts(log.astype({"symptom_id": "Int64", "step": "Int64"}))


def _apply_symptom_texts(log: pd.DataFrame) -> pd.DataFrame:
    """Put the hand-written symptom_text of symptom_texts.csv on each corrective record.

    A text is used only if its row matches the record (asset, date, symptom, step);
    otherwise the template stays and validate_log reports it.
    """
    if not config.SYMPTOM_TEXTS_CSV.is_file():
        return log
    texts = pd.read_csv(config.SYMPTOM_TEXTS_CSV, dtype=str, keep_default_na=False)
    by_id = texts.set_index("incident_id")
    log = log.copy()
    for i in log.index[log["type"] == "corrective"]:
        incident_id = log.at[i, "incident_id"]
        if incident_id not in by_id.index:
            continue
        hand = by_id.loc[incident_id]
        if [str(log.at[i, c]) for c in TEXT_KEYS] == [hand[c] for c in TEXT_KEYS]:
            log.at[i, "symptom_text"] = hand["symptom_text"]
    return log


def _fault_rows() -> list[Fault]:
    """The fault table as a list of dicts."""
    return load_faults().to_dict(orient="records")


def _record(day: date, asset_id: str, rng: random.Random, **fields: object) -> dict:
    """A record with the fields common to every type; downtime from the level."""
    level = fields.pop("level")
    low, high = DOWNTIME_HOURS[level]
    return {
        "date": day,
        "asset_id": asset_id,
        "downtime_h": round(rng.uniform(low, high), 1),
        "technician": rng.choice(TECHNICIANS),
        "resolved": True,
        **fields,
    }


def _corrective(day: date, asset_id: str, fault: Fault, rng: random.Random, **overrides) -> dict:
    """A corrective record whose cause, action and parts come from the fault table."""
    fields = {
        "type": "corrective",
        "symptom_id": int(fault["symptom_id"]),
        "step": int(fault["step"]),
        "symptom_text": TEMPLATE.format(symptom=fault["symptom"]),
        "cause": fault["cause"],
        "action": fault["action_taken"],
        "parts_used": fault["parts"],
        "level": fault["level"],
    }
    return _record(day, asset_id, rng, **{**fields, **overrides})


def _preventive_records(in_service: dict[str, date], rng: random.Random) -> list[dict]:
    """A quarterly PMCS per machine, from its in-service date (or START_DATE) to AS_OF."""
    records = []
    for asset_id, since in sorted(in_service.items()):
        day = max(START_DATE, since) + timedelta(days=rng.randint(0, PMCS_FIRST_MAX_DAYS))
        while day <= AS_OF:
            parts = [PMCS_OIL] + ([PMCS_AIR_FILTER] if rng.random() < AIR_FILTER_SHARE else [])
            records.append(
                _record(
                    day,
                    asset_id,
                    rng,
                    type="preventive",
                    symptom_id=None,
                    step=None,
                    symptom_text=PMCS_TEXT,
                    cause=PMCS_CAUSE,
                    action=PMCS_ACTION,
                    parts_used=PART_SEPARATOR.join(parts),
                    level="preventive",
                )
            )
            day += timedelta(
                days=PMCS_INTERVAL_DAYS + rng.randint(-PMCS_JITTER_DAYS, PMCS_JITTER_DAYS)
            )
    return records


def _planted_records(steps: dict[tuple[int, int], Fault], rng: random.Random) -> list[dict]:
    """The planted patterns of GEN-03 (demo) and GEN-01 (linked symptoms), by rule."""
    records = [
        _corrective(AS_OF - timedelta(days=d), DEMO_ASSET, steps[OVERHEATING], rng)
        for d in OVERHEATING_DAYS
    ]
    records.append(
        _corrective(
            AS_OF - timedelta(days=BELT_DAYS),
            DEMO_ASSET,
            steps[BELT],
            rng,
            action=BELT_ACTION,
            parts_used="",  # the belt was not replaced
            resolved=False,
        )
    )
    for days in LINKED_DAYS:
        first_day = AS_OF - timedelta(days=days)
        gap = LINKED_GAP_DAYS + rng.randint(-LINKED_GAP_JITTER, LINKED_GAP_JITTER)
        keys = [k for k in steps if k[0] == LINKED_SECOND_SYMPTOM and k not in DIAGNOSTIC_ONLY]
        second = _weighted_step(keys, rng)
        records.append(_corrective(first_day, LINKED_ASSET, steps[LINKED_FIRST], rng))
        records.append(
            _corrective(first_day + timedelta(days=gap), LINKED_ASSET, steps[second], rng)
        )
    return records


def _random_correctives(
    in_service: dict[str, date],
    steps: dict[tuple[int, int], Fault],
    planted: list[dict],
    rng: random.Random,
) -> list[dict]:
    """Corrective records at random dates (GEN-05: every 21 ± 5 days), no two on a day."""
    used = {(r["asset_id"], r["date"]) for r in planted if r["type"] == "corrective"}
    dates: dict[str, list[date]] = {}
    for asset_id, total in CORRECTIVES_PER_ASSET.items():
        count = total - sum(1 for owner, _ in used if owner == asset_id)
        first = max(START_DATE, in_service[asset_id])
        span = [first + timedelta(days=n) for n in range((AS_OF - first).days + 1)]
        free = [day for day in span if (asset_id, day) not in used]
        dates[asset_id] = sorted(rng.sample(free, count))
    day = START_DATE + timedelta(days=rng.randint(0, FREQUENT_INTERVAL_DAYS))
    dates[FREQUENT_ASSET] = []
    while day <= AS_OF:
        dates[FREQUENT_ASSET].append(day)
        jitter = rng.randint(-FREQUENT_JITTER_DAYS, FREQUENT_JITTER_DAYS)
        day += timedelta(days=FREQUENT_INTERVAL_DAYS + jitter)
    records = []
    for asset_id in sorted(dates):
        for day in dates[asset_id]:
            key = _draw_fault(asset_id, day, steps, rng)
            records.append(_corrective(day, asset_id, steps[key], rng))
    return records


def _allowed(asset_id: str, day: date, key: tuple[int, int], fault: Fault) -> bool:
    """Tell whether a random corrective may use this step (keeps planted patterns clear)."""
    symptom_id, _ = key
    if key in DIAGNOSTIC_ONLY:
        return False
    if asset_id == DEMO_ASSET:
        recent = (AS_OF - day).days <= DEMO_WINDOW_DAYS
        return fault["cause"] != DEMO_EXCLUDED_CAUSE and not (symptom_id == 11 and recent)
    if asset_id == LINKED_ASSET:
        return symptom_id not in (LINKED_FIRST[0], LINKED_SECOND_SYMPTOM)
    if asset_id == NEW_ASSET:
        return fault["level"] == "operator"  # a simple first incident
    return True


def _symptom_weight(asset_id: str, day: date, symptom_id: int) -> float:
    """Draw weight of a symptom: common/rare share, winter and GEN-05 factors."""
    rare = len({key[0] for key in _all_keys()}) - len(COMMON_SYMPTOMS)
    weight = COMMON_SHARE / len(COMMON_SYMPTOMS)
    if symptom_id not in COMMON_SYMPTOMS:
        weight = (1 - COMMON_SHARE) / rare
    if day.month in WINTER_MONTHS and symptom_id in WINTER_SYMPTOMS:
        weight *= WINTER_FACTOR
    if asset_id == FREQUENT_ASSET and symptom_id in FREQUENT_SYMPTOMS:
        weight *= FREQUENT_FACTOR
    return weight


def _all_keys() -> list[tuple[int, int]]:
    """All (symptom_id, step) pairs of the fault table."""
    return [(int(f["symptom_id"]), int(f["step"])) for f in _fault_rows()]


def _draw_fault(
    asset_id: str, day: date, steps: dict[tuple[int, int], Fault], rng: random.Random
) -> tuple[int, int]:
    """Draw a symptom by weight, then one of its allowed steps."""
    allowed = [k for k, f in steps.items() if _allowed(asset_id, day, k, f)]
    symptoms = sorted({k[0] for k in allowed})
    weights = [_symptom_weight(asset_id, day, s) for s in symptoms]
    symptom_id = rng.choices(symptoms, weights=weights)[0]
    return _weighted_step([k for k in allowed if k[0] == symptom_id], rng)


def _weighted_step(keys: list[tuple[int, int]], rng: random.Random) -> tuple[int, int]:
    """Draw one of the given steps; earlier steps are more likely (weight 1/step)."""
    return rng.choices(keys, weights=[1 / k[1] for k in keys])[0]


def _cause_words(cause: str, title: str) -> set[str]:
    """Words of the cause that must not appear in the text (those of the title may)."""
    words = set(re.findall(r"[a-z]{3,}", cause.lower()))
    return words - set(re.findall(r"[a-z]{3,}", title.lower())) - STOPWORDS


def validate_log(log: pd.DataFrame) -> list[str]:
    """Check the log against the plan, print a summary and return the failed checks."""
    faults = {(int(f["symptom_id"]), int(f["step"])): f for f in _fault_rows()}
    items = set(load_inventory()["item"])
    in_service = dict(zip(load_assets()["asset_id"], load_assets()["in_service_date"], strict=True))
    corrective = log[log["type"] == "corrective"].copy()
    corrective["day"] = pd.to_datetime(corrective["date"])
    failures: list[str] = []

    def check(condition: bool, message: str) -> None:
        print(f"  [{'ok' if condition else 'FAIL'}] {message}")
        if not condition:
            failures.append(message)

    print("Records by type:", log["type"].value_counts().to_dict())
    print("Correctives by machine:", corrective["asset_id"].value_counts().sort_index().to_dict())
    print(f"Dates: {log['date'].min()} to {log['date'].max()}")
    print("Checks:")
    check(
        START_DATE.isoformat() <= log["date"].min() and log["date"].max() <= AS_OF.isoformat(),
        "all dates within the period",
    )
    check(all(log["date"] >= log["asset_id"].map(in_service)), "no record before in-service date")
    check(
        list(log["incident_id"]) == [f"INC-{n:04d}" for n in range(1, len(log) + 1)],
        "incident ids sequential in date order",
    )
    _check_planted(corrective, check)
    _check_mtbf(corrective, check)
    _check_winter(corrective, check)
    keys = list(zip(corrective["symptom_id"], corrective["step"], strict=True))
    check(all(k in faults for k in keys), "every (symptom_id, step) exists in faults.csv")
    check(not DIAGNOSTIC_ONLY & set(keys), "no diagnostic-only step (1.2, 10.2) as a cause")
    check(
        all(faults[k]["cause"] == c for k, c in zip(keys, corrective["cause"], strict=True)),
        "every cause matches faults.csv",
    )
    used = {p for parts in log["parts_used"] if parts for p in parts.split(PART_SEPARATOR)}
    check(used <= items, "every part exists in inventory.csv")
    required = [c for c in INCIDENT_COLUMNS if c not in ("symptom_id", "step", "parts_used")]
    check(
        not (log[required].astype(str).apply(lambda col: col.str.strip()) == "").any().any(),
        "no empty required value",
    )
    check(
        corrective[["symptom_id", "step"]].notna().all().all(), "correctives have symptom and step"
    )
    templated = corrective["symptom_text"].str.startswith(TEMPLATE.format(symptom=""))
    check(
        not templated.any(), f"every corrective has a hand-written text ({templated.sum()} missing)"
    )
    titles = {int(f["symptom_id"]): f["symptom"] for f in _fault_rows()}
    leaks = [
        row.incident_id
        for row in corrective.itertuples()
        if any(
            re.search(rf"\b{word}", row.symptom_text.lower())
            for word in _cause_words(row.cause, titles[int(row.symptom_id)])
        )
    ]
    check(not leaks, f"no symptom_text names its cause {leaks}")
    return failures


def _check_planted(corrective: pd.DataFrame, check) -> None:
    """Check the GEN-03, GEN-01 and GEN-06 planted patterns."""
    demo = corrective[corrective["asset_id"] == DEMO_ASSET]
    recent = demo[demo["day"] >= pd.Timestamp(AS_OF - timedelta(days=DEMO_WINDOW_DAYS))]
    overheating = recent[recent["symptom_id"] == OVERHEATING[0]]
    expected = sorted((AS_OF - timedelta(days=d)).isoformat() for d in OVERHEATING_DAYS)
    check(
        sorted(overheating["date"]) == expected
        and set(overheating["action"]) == {"Coolant topped up"},
        "GEN-03: exactly 3 overheating events in 180 days, all closed by a coolant top-up",
    )
    belt = demo[(demo["symptom_id"] == BELT[0]) & (demo["step"] == BELT[1])]
    check(
        len(belt) == 1 and not belt["resolved"].iloc[0] and belt["action"].iloc[0] == BELT_ACTION,
        "GEN-03: one unresolved worn-fan-belt incident",
    )
    check(int((~corrective["resolved"]).sum()) == 1, "the fan belt is the only open incident")
    linked = corrective[corrective["asset_id"] == LINKED_ASSET].sort_values("day")
    pairs = 0
    for first_day in linked[linked["symptom_id"] == LINKED_FIRST[0]]["day"]:
        gaps = (linked[linked["symptom_id"] == LINKED_SECOND_SYMPTOM]["day"] - first_day).dt.days
        pairs += bool(
            (
                (gaps >= LINKED_GAP_DAYS - LINKED_GAP_JITTER)
                & (gaps <= LINKED_GAP_DAYS + LINKED_GAP_JITTER)
            ).any()
        )
    check(pairs == len(LINKED_DAYS), "GEN-01: low oil pressure followed by a sudden stop, twice")
    check(int((corrective["asset_id"] == NEW_ASSET).sum()) == 1, "GEN-06: one corrective only")


def _mtbf_days(days: pd.Series) -> float | None:
    """Mean days between consecutive correctives; None with fewer than 2."""
    gaps = days.sort_values().diff().dt.days.dropna()
    return float(gaps.mean()) if len(gaps) else None


def _check_mtbf(corrective: pd.DataFrame, check) -> None:
    """GEN-05 must fail much more often: MTBF below half of the fleet median."""
    mtbf = {a: _mtbf_days(g["day"]) for a, g in corrective.groupby("asset_id")}
    values = pd.Series({a: m for a, m in mtbf.items() if m is not None})
    print("  MTBF (days):", {a: round(m, 1) for a, m in values.items()})
    check(values[FREQUENT_ASSET] < values.median() / 2, "GEN-05 MTBF < half the fleet median")


def _check_winter(corrective: pd.DataFrame, check) -> None:
    """Battery and starting trouble (1, 2, 12) weigh more in winter than in the rest of the year."""
    winter = corrective["day"].dt.month.isin(WINTER_MONTHS)
    share = corrective["symptom_id"].isin(WINTER_SYMPTOMS)
    in_winter, rest = share[winter].mean(), share[~winter].mean()
    print(f"  share of symptoms 1, 2, 12: winter {in_winter:.0%}, rest of the year {rest:.0%}")
    check(in_winter > rest, "symptoms 1, 2 and 12 weigh more in winter")


def main() -> None:
    """Generate, validate and save the log, then build the database."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED, help="random seed (default 42)")
    parser.add_argument(
        "--db-only", action="store_true", help="only rebuild incidents.db from the CSV"
    )
    args = parser.parse_args()
    if args.db_only:
        print(f"Built {config.INCIDENTS_DB} with {build_database()} incidents")
        return
    log = generate(args.seed)
    failures = validate_log(log)
    print(f"\n{SAMPLE_ROWS} random rows (seed {args.seed}):")
    columns = ["incident_id", "date", "asset_id", "symptom_id", "step", "cause", "symptom_text"]
    print(log.sample(SAMPLE_ROWS, random_state=args.seed)[columns].to_string(index=False))
    if failures:
        print(f"\n{len(failures)} check(s) failed; nothing written.")
        sys.exit(1)
    log.to_csv(config.INCIDENTS_CSV, index=False)
    print(f"\nWrote {len(log)} records to {config.INCIDENTS_CSV}")
    print(f"Built {config.INCIDENTS_DB} with {build_database()} incidents")


if __name__ == "__main__":
    main()
