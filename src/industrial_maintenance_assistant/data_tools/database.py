"""Build incidents.db, the SQLite copy of the incident log that the history tools query.

incidents.csv is the versioned source; this module turns it into a typed table with
indexes. The tools only read the result, through store.connect_incidents().
"""

import sqlite3
from contextlib import closing
from pathlib import Path

import pandas as pd

from industrial_maintenance_assistant import config

INCIDENT_COLUMNS = [
    "incident_id",
    "date",
    "asset_id",
    "type",
    "symptom_id",
    "step",
    "symptom_text",
    "cause",
    "action",
    "parts_used",
    "downtime_h",
    "technician",
    "wo_id",
    "resolved",
]

_SCHEMA = """
CREATE TABLE incidents (
    incident_id  TEXT PRIMARY KEY,
    date         TEXT NOT NULL,              -- YYYY-MM-DD
    asset_id     TEXT NOT NULL,
    type         TEXT NOT NULL CHECK (type IN ('corrective', 'preventive')),
    symptom_id   INTEGER,                    -- NULL for preventive records
    step         INTEGER,                    -- NULL for preventive records
    symptom_text TEXT NOT NULL,
    cause        TEXT NOT NULL,
    action       TEXT NOT NULL,
    parts_used   TEXT NOT NULL,              -- inventory items separated by "; "
    downtime_h   REAL NOT NULL,
    technician   TEXT NOT NULL,
    wo_id        TEXT NOT NULL UNIQUE,
    resolved     INTEGER NOT NULL CHECK (resolved IN (0, 1))
);
CREATE INDEX idx_incidents_asset_date ON incidents (asset_id, date);
CREATE INDEX idx_incidents_asset_symptom ON incidents (asset_id, symptom_id);
"""


def build_database(
    csv_path: Path = config.INCIDENTS_CSV, db_path: Path = config.INCIDENTS_DB
) -> int:
    """Rebuild the incidents table from the CSV log.

    The database is written to a temporary file that replaces db_path only at the
    end, so a failed build never leaves a half-written database.

    Args:
        csv_path: The incident log (columns of INCIDENT_COLUMNS, in that order).
        db_path: The database to (re)create.

    Returns:
        Number of incidents written.

    Raises:
        FileNotFoundError: If csv_path does not exist.
        ValueError: If the CSV columns are not INCIDENT_COLUMNS.
    """
    rows = _read_rows(csv_path)
    tmp_path = db_path.with_name(db_path.name + ".tmp")
    tmp_path.unlink(missing_ok=True)
    with closing(sqlite3.connect(tmp_path)) as connection:
        connection.executescript(_SCHEMA)
        placeholders = ", ".join("?" for _ in INCIDENT_COLUMNS)
        connection.executemany(f"INSERT INTO incidents VALUES ({placeholders})", rows)
        connection.commit()
    tmp_path.replace(db_path)
    return len(rows)


def _read_rows(csv_path: Path) -> list[tuple]:
    """Read the CSV and convert each row to the SQL types of the table."""
    if not csv_path.is_file():
        raise FileNotFoundError(f"Incident log not found: {csv_path}")
    log = pd.read_csv(csv_path, dtype=str, keep_default_na=False)
    if list(log.columns) != INCIDENT_COLUMNS:
        raise ValueError(f"Unexpected columns in {csv_path}: {list(log.columns)}")
    return [
        (
            row.incident_id,
            row.date,
            row.asset_id,
            row.type,
            int(row.symptom_id) if row.symptom_id else None,
            int(row.step) if row.step else None,
            row.symptom_text,
            row.cause,
            row.action,
            row.parts_used,
            float(row.downtime_h),
            row.technician,
            row.wo_id,
            1 if row.resolved == "True" else 0,
        )
        for row in log.itertuples(index=False)
    ]
