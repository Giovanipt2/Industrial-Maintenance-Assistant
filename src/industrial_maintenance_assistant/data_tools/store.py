"""Loaders of the data files and the read-only connection to the incident log.

The data tools read faults.csv, assets.csv, inventory.csv and incidents.db only
through these functions.
"""

import sqlite3
from functools import lru_cache
from pathlib import Path

import pandas as pd

from industrial_maintenance_assistant import config

DB_BUILD_COMMAND = "uv run python scripts/generate_incidents.py"


def _read_csv(path: Path) -> pd.DataFrame:
    """Read a CSV as text, keeping empty cells as "" and codes such as "0009" intact."""
    if not path.is_file():
        raise FileNotFoundError(f"Data file not found: {path}")
    return pd.read_csv(path, dtype=str, keep_default_na=False)


@lru_cache(maxsize=1)
def load_faults() -> pd.DataFrame:
    """Load the fault table (faults.csv).

    Read once per process (lru_cache); the returned DataFrame is shared, so
    callers must not modify it.

    Returns:
        One row per troubleshooting step; symptom_id, step and page are integers,
        the other columns are strings.

    Raises:
        FileNotFoundError: If faults.csv is missing.
    """
    return _read_csv(config.FAULTS_CSV).astype({"symptom_id": int, "step": int, "page": int})


@lru_cache(maxsize=1)
def load_assets() -> pd.DataFrame:
    """Load the fleet (assets.csv).

    Read once per process (lru_cache); callers must not modify the DataFrame.

    Returns:
        One row per generator; operating_hours is an integer, the rest strings.

    Raises:
        FileNotFoundError: If assets.csv is missing.
    """
    return _read_csv(config.ASSETS_CSV).astype({"operating_hours": int})


@lru_cache(maxsize=1)
def load_inventory() -> pd.DataFrame:
    """Load the parts inventory (inventory.csv).

    Read once per process (lru_cache); callers must not modify the DataFrame.

    Returns:
        One row per item; quantity and lead_time_days are integers, the rest strings.

    Raises:
        FileNotFoundError: If inventory.csv is missing.
    """
    return _read_csv(config.INVENTORY_CSV).astype({"quantity": int, "lead_time_days": int})


def connect_incidents() -> sqlite3.Connection:
    """Open a read-only connection to the incident log (incidents.db).

    Not cached: a sqlite3 connection should stay in the thread that created it,
    and the agent may run tool calls in parallel threads. Opening one is cheap.
    The caller closes it.

    Returns:
        A connection opened with mode=ro, so no tool can write to the log.

    Raises:
        FileNotFoundError: If incidents.db has not been built yet.
    """
    if not config.INCIDENTS_DB.is_file():
        raise FileNotFoundError(f"{config.INCIDENTS_DB} not found. Run: {DB_BUILD_COMMAND}")
    # as_uri() percent-encodes the spaces and accents of the project path.
    return sqlite3.connect(f"{config.INCIDENTS_DB.as_uri()}?mode=ro", uri=True)
