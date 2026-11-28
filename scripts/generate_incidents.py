"""Seeded synthetic incident generation (Person 2).

Builds ``data/processed/incidents.csv`` and ``data/processed/incidents.db``
from ``data/processed/assets.csv`` and ``data/processed/faults.csv`` with
planted failure patterns for each machine in the fleet.

Run:  python scripts/generate_incidents.py
"""

from __future__ import annotations

import csv
import random
import sqlite3
from datetime import date, timedelta
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = _ROOT / "data" / "processed"
ASSETS_PATH = DATA_DIR / "assets.csv"
FAULTS_PATH = DATA_DIR / "faults.csv"
INCIDENTS_CSV_PATH = DATA_DIR / "incidents.csv"
INCIDENTS_DB_PATH = DATA_DIR / "incidents.db"

SEED = 42
RNG = random.Random(SEED)

START_DATE = date(2024, 1, 1)
END_DATE = date(2026, 12, 31)

TECHNICIANS = ["T1", "T2", "T3", "T4"]
SYMPTOM_IDS = list(range(1, 20))
SYMPTOM_TEXT: dict[int, str] = {}


def _load_assets() -> list[dict]:
    with ASSETS_PATH.open(newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def _load_faults() -> dict[int, str]:
    table: dict[int, str] = {}
    with FAULTS_PATH.open(newline="", encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            sid = int(row["symptom_id"])
            if sid not in table:
                table[sid] = row["symptom"]
    return table


def _random_date_between(start: date, end: date) -> date:
    delta = (end - start).days
    return start + timedelta(days=RNG.randint(0, delta))


def _is_winter(d: date) -> bool:
    return d.month in (12, 1, 2)


def _symptom_text(sid: int) -> str:
    return SYMPTOM_TEXT.get(sid, f"symptom {sid}")


def _plant_g01(incidents: list[dict], next_id: int) -> int:
    """GEN-01: Low oil pressure, then ~2 weeks later engine stops suddenly."""
    d1 = _random_date_between(START_DATE, date(2025, 6, 1))
    incidents.append({
        "incident_id": f"INC-{next_id:04d}",
        "date": d1.isoformat(),
        "asset_id": "GEN-01",
        "type": "corrective",
        "symptom_id": 4,
        "symptom_text": _symptom_text(4),
        "cause": "low oil pressure",
        "action": "topped up oil, replaced oil filter",
        "parts_used": "oil filter, engine oil 15W-40",
        "downtime_h": 2.0,
        "technician": RNG.choice(TECHNICIANS),
        "wo_id": f"WO-{next_id:04d}",
        "resolved": "yes",
    })
    next_id += 1
    d2 = d1 + timedelta(days=RNG.randint(10, 20))
    incidents.append({
        "incident_id": f"INC-{next_id:04d}",
        "date": d2.isoformat(),
        "asset_id": "GEN-01",
        "type": "corrective",
        "symptom_id": 2,
        "symptom_text": _symptom_text(2),
        "cause": "engine seized due to oil starvation",
        "action": "engine overhaul",
        "parts_used": "engine oil, gasket set",
        "downtime_h": 24.0,
        "technician": RNG.choice(TECHNICIANS),
        "wo_id": f"WO-{next_id:04d}",
        "resolved": "yes",
    })
    next_id += 1
    return next_id


def _plant_g02(incidents: list[dict], next_id: int) -> int:
    """GEN-02: Normal — control machine, very few failures."""
    d = _random_date_between(START_DATE, END_DATE)
    incidents.append({
        "incident_id": f"INC-{next_id:04d}",
        "date": d.isoformat(),
        "asset_id": "GEN-02",
        "type": "preventive",
        "symptom_id": None,
        "symptom_text": None,
        "cause": None,
        "action": "scheduled maintenance",
        "parts_used": "oil filter, fuel filter",
        "downtime_h": 1.0,
        "technician": RNG.choice(TECHNICIANS),
        "wo_id": f"WO-{next_id:04d}",
        "resolved": "yes",
    })
    next_id += 1
    return next_id


def _plant_g03(incidents: list[dict], next_id: int) -> int:
    """GEN-03: Demo case — 4 overheating events in 6 months.
    First 3 were "coolant topped up", 4th reveals real cause.
    """
    base = date(2026, 6, 1)
    for _ in range(3):
        d = base + timedelta(days=RNG.randint(0, 45))
        incidents.append({
            "incident_id": f"INC-{next_id:04d}",
            "date": d.isoformat(),
            "asset_id": "GEN-03",
            "type": "corrective",
            "symptom_id": 5,
            "symptom_text": _symptom_text(5),
            "cause": "low coolant level",
            "action": "coolant topped up",
            "parts_used": "coolant (5L)",
            "downtime_h": 0.5,
            "technician": RNG.choice(TECHNICIANS),
            "wo_id": f"WO-{next_id:04d}",
            "resolved": "yes",
        })
        next_id += 1
    d4 = base + timedelta(days=RNG.randint(90, 120))
    incidents.append({
        "incident_id": f"INC-{next_id:04d}",
        "date": d4.isoformat(),
        "asset_id": "GEN-03",
        "type": "corrective",
        "symptom_id": 5,
        "symptom_text": _symptom_text(5),
        "cause": "stuck thermostat + blocked radiator",
        "action": "replace thermostat, clean radiator",
        "parts_used": "thermostat, coolant (5L)",
        "downtime_h": 6.0,
        "technician": RNG.choice(TECHNICIANS),
        "wo_id": f"WO-{next_id:04d}",
        "resolved": "yes",
    })
    next_id += 1
    return next_id


def _plant_g04(incidents: list[dict], next_id: int) -> int:
    """GEN-04: Low usage, few failures."""
    d = _random_date_between(START_DATE, END_DATE)
    incidents.append({
        "incident_id": f"INC-{next_id:04d}",
        "date": d.isoformat(),
        "asset_id": "GEN-04",
        "type": "preventive",
        "symptom_id": None,
        "symptom_text": None,
        "cause": None,
        "action": "scheduled maintenance",
        "parts_used": "oil filter",
        "downtime_h": 0.5,
        "technician": RNG.choice(TECHNICIANS),
        "wo_id": f"WO-{next_id:04d}",
        "resolved": "yes",
    })
    next_id += 1
    return next_id


def _plant_g05(incidents: list[dict], next_id: int) -> int:
    """GEN-05: Old, high hours — fails every ~3 weeks (low MTBF)."""
    d = START_DATE
    while d <= END_DATE:
        incidents.append({
            "incident_id": f"INC-{next_id:04d}",
            "date": d.isoformat(),
            "asset_id": "GEN-05",
            "type": "corrective",
            "symptom_id": RNG.choice([1, 2, 4, 7]),
            "symptom_text": None,
            "cause": "age-related wear",
            "action": "component replacement",
            "parts_used": RNG.choice([
                "fuel filter", "battery 12V 100Ah", "v-belt alternator",
            ]),
            "downtime_h": RNG.uniform(2.0, 8.0),
            "technician": RNG.choice(TECHNICIANS),
            "wo_id": f"WO-{next_id:04d}",
            "resolved": "yes",
        })
        next_id += 1
        d += timedelta(days=RNG.randint(18, 25))
    return next_id


def _plant_g06(incidents: list[dict], next_id: int) -> int:
    """GEN-06: New, almost no history — diagnosis relies on manual only."""
    d = _random_date_between(date(2024, 3, 1), END_DATE)
    incidents.append({
        "incident_id": f"INC-{next_id:04d}",
        "date": d.isoformat(),
        "asset_id": "GEN-06",
        "type": "preventive",
        "symptom_id": None,
        "symptom_text": None,
        "cause": None,
        "action": "commissioning checks",
        "parts_used": "",
        "downtime_h": 0.5,
        "technician": RNG.choice(TECHNICIANS),
        "wo_id": f"WO-{next_id:04d}",
        "resolved": "yes",
    })
    next_id += 1
    return next_id


def _add_background(incidents: list[dict], next_id: int) -> int:
    """Add random background corrective + preventive incidents across fleet."""
    asset_ids = ["GEN-01", "GEN-02", "GEN-03", "GEN-04", "GEN-05", "GEN-06"]
    n_corrective = RNG.randint(90, 110)
    n_preventive = RNG.randint(40, 55)
    for _ in range(n_corrective):
        d = _random_date_between(START_DATE, END_DATE)
        asset = RNG.choice(asset_ids)
        sid = RNG.choice(SYMPTOM_IDS)
        if _is_winter(d) and RNG.random() < 0.4:
            sid = RNG.choice([1, 7])
        incidents.append({
            "incident_id": f"INC-{next_id:04d}",
            "date": d.isoformat(),
            "asset_id": asset,
            "type": "corrective",
            "symptom_id": sid,
            "symptom_text": _symptom_text(sid),
            "cause": RNG.choice(["wear", "leak", "electrical", "contamination"]),
            "action": RNG.choice([
                "component replaced", "adjusted", "topped up", "cleaned",
                "repaired", "replaced",
            ]),
            "parts_used": RNG.choice([
                "", "oil filter", "fuel filter", "coolant (5L)",
                "battery 12V 100Ah", "air filter",
            ]),
            "downtime_h": round(RNG.uniform(0.5, 12.0), 1),
            "technician": RNG.choice(TECHNICIANS),
            "wo_id": f"WO-{next_id:04d}",
            "resolved": "yes",
        })
        next_id += 1
    for _ in range(n_preventive):
        d = _random_date_between(START_DATE, END_DATE)
        asset = RNG.choice(asset_ids)
        incidents.append({
            "incident_id": f"INC-{next_id:04d}",
            "date": d.isoformat(),
            "asset_id": asset,
            "type": "preventive",
            "symptom_id": None,
            "symptom_text": None,
            "cause": None,
            "action": "scheduled maintenance",
            "parts_used": RNG.choice([
                "oil filter, fuel filter", "oil filter", "",
            ]),
            "downtime_h": round(RNG.uniform(0.5, 2.0), 1),
            "technician": RNG.choice(TECHNICIANS),
            "wo_id": f"WO-{next_id:04d}",
            "resolved": "yes",
        })
        next_id += 1
    return next_id


def generate() -> None:
    global SYMPTOM_TEXT
    SYMPTOM_TEXT = _load_faults()
    incidents: list[dict] = []
    next_id = 1
    next_id = _plant_g01(incidents, next_id)
    next_id = _plant_g02(incidents, next_id)
    next_id = _plant_g03(incidents, next_id)
    next_id = _plant_g04(incidents, next_id)
    next_id = _plant_g05(incidents, next_id)
    next_id = _plant_g06(incidents, next_id)
    next_id = _add_background(incidents, next_id)
    incidents.sort(key=lambda r: r["date"])
    for i, row in enumerate(incidents, start=1):
        row["incident_id"] = f"INC-{i:04d}"
        row["wo_id"] = f"WO-{i:04d}"
    fields = [
        "incident_id", "date", "asset_id", "type", "symptom_id",
        "symptom_text", "cause", "action", "parts_used", "downtime_h",
        "technician", "wo_id", "resolved",
    ]
    with INCIDENTS_CSV_PATH.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=fields)
        writer.writeheader()
        for row in incidents:
            writer.writerow(row)
    if INCIDENTS_DB_PATH.exists():
        INCIDENTS_DB_PATH.unlink()
    conn = sqlite3.connect(str(INCIDENTS_DB_PATH))
    cur = conn.cursor()
    cur.execute("""
        CREATE TABLE incidents (
            incident_id TEXT PRIMARY KEY,
            date TEXT,
            asset_id TEXT,
            type TEXT,
            symptom_id INTEGER,
            symptom_text TEXT,
            cause TEXT,
            action TEXT,
            parts_used TEXT,
            downtime_h REAL,
            technician TEXT,
            wo_id TEXT,
            resolved TEXT
        )
    """)
    for row in incidents:
        cur.execute(
            """INSERT INTO incidents
               (incident_id, date, asset_id, type, symptom_id, symptom_text,
                cause, action, parts_used, downtime_h, technician, wo_id, resolved)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                row["incident_id"], row["date"], row["asset_id"], row["type"],
                row["symptom_id"], row["symptom_text"], row["cause"],
                row["action"], row["parts_used"], row["downtime_h"],
                row["technician"], row["wo_id"], row["resolved"],
            ),
        )
    conn.commit()
    conn.close()
    print(f"Generated {len(incidents)} incidents -> {INCIDENTS_CSV_PATH}")
    print(f"SQLite DB -> {INCIDENTS_DB_PATH}")


if __name__ == "__main__":
    generate()