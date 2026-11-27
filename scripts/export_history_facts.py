"""Export exact answers about the incident history for the evaluation (history_facts.json).

Computed with pandas directly from incidents.csv, never by calling query_incidents or
asset_stats, which these facts are meant to test. New facts carry "verified": false;
a fact keeps its "verified" flag when it is regenerated with the same answer.
"""

import argparse
import json
from datetime import timedelta

import pandas as pd

from industrial_maintenance_assistant import config
from industrial_maintenance_assistant.data_tools.store import load_faults

FACTS_JSON = config.EVAL_DATA_DIR / "history_facts.json"
AS_OF = config.AS_OF_DATE
OVERHEATING, LOW_OIL_PRESSURE, SUDDEN_STOP = 11, 10, 4
WINTER_MONTHS, WINTER_SYMPTOMS = (12, 1, 2), (1, 2, 12)


def load_log() -> pd.DataFrame:
    """The incident log, with a datetime column "day" and integer symptom ids (0 if none)."""
    log = pd.read_csv(config.INCIDENTS_CSV, dtype=str, keep_default_na=False)
    log["symptom_id"] = log["symptom_id"].replace("", "0").astype(int)
    return log.assign(day=pd.to_datetime(log["date"]), downtime_h=log["downtime_h"].astype(float))


def window(log: pd.DataFrame, days: int) -> pd.DataFrame:
    """Corrective records dated from AS_OF - days to AS_OF (both included)."""
    start = pd.Timestamp(AS_OF - timedelta(days=days))
    return log[(log["type"] == "corrective") & (log["day"] >= start)]


def mtbf(rows: pd.DataFrame) -> float | None:
    """Mean days between consecutive records, one decimal; None with fewer than 2."""
    gaps = rows["day"].sort_values().diff().dt.days.dropna()
    return round(float(gaps.mean()), 1) if len(gaps) else None


def fact(
    question: str, answer: object, asset_id: str | None, symptom_id: int | None, computation: str
) -> dict:
    """One fact record (the id is set later)."""
    return {
        "question": question,
        "answer": answer,
        "asset_id": asset_id,
        "symptom_id": symptom_id,
        "computation": computation,
        "verified": False,
    }


def build_facts(log: pd.DataFrame) -> list[dict]:
    """Compute the history facts from the log."""
    titles = load_faults().groupby("symptom_id")["symptom"].first()
    corrective = log[log["type"] == "corrective"]
    last_180, last_365 = window(log, 180), window(log, 365)
    gen03_180 = last_180[last_180["asset_id"] == "GEN-03"]
    overheating = gen03_180[gen03_180["symptom_id"] == OVERHEATING]
    by_asset = last_365["asset_id"].value_counts()
    top_asset = by_asset.sort_index().idxmax()
    gen05 = last_365[last_365["asset_id"] == "GEN-05"]
    gen05_symptom = gen05["symptom_id"].value_counts().sort_index().idxmax()
    gen04_last = log[log["asset_id"] == "GEN-04"].iloc[-1]
    open_records = log[log["resolved"] == "False"]
    gen01_pmcs = log[(log["asset_id"] == "GEN-01") & (log["type"] == "preventive")]
    year_2026 = corrective[corrective["date"] >= "2026-01-01"]
    return [
        fact(
            "How many times has GEN-03 overheated in the last 180 days?",
            len(overheating),
            "GEN-03",
            OVERHEATING,
            "corrective records of GEN-03, symptom 11, dated AS_OF-180 to AS_OF",
        ),
        fact(
            "What was done each time GEN-03 overheated in the last 180 days?",
            sorted(set(overheating["action"])),
            "GEN-03",
            OVERHEATING,
            "distinct actions of the records of fact H01",
        ),
        fact(
            "Is there an open (unresolved) work order on GEN-03?",
            list(open_records[open_records["asset_id"] == "GEN-03"]["wo_id"]),
            "GEN-03",
            None,
            "wo_id of GEN-03 records with resolved False",
        ),
        fact(
            "How many low oil pressure incidents did GEN-02 have in 2026?",
            int(
                (
                    (year_2026["asset_id"] == "GEN-02")
                    & (year_2026["symptom_id"] == LOW_OIL_PRESSURE)
                ).sum()
            ),
            "GEN-02",
            LOW_OIL_PRESSURE,
            "corrective records of GEN-02, symptom 10, dated 2026-01-01 to AS_OF",
        ),
        fact(
            "What is the MTBF of GEN-05 over the last 365 days, in days?",
            mtbf(gen05),
            "GEN-05",
            None,
            "mean days between consecutive GEN-05 correctives dated AS_OF-365 to AS_OF",
        ),
        fact(
            "Which machine had the most failures over the last 365 days, and how many?",
            {"asset_id": top_asset, "failures": int(by_asset[top_asset])},
            None,
            None,
            "corrective records dated AS_OF-365 to AS_OF, counted per machine",
        ),
        fact(
            "What is the most frequent symptom of GEN-05 over the last 365 days?",
            {
                "symptom_id": int(gen05_symptom),
                "symptom": titles[gen05_symptom],
                "count": int((gen05["symptom_id"] == gen05_symptom).sum()),
            },
            "GEN-05",
            int(gen05_symptom),
            "GEN-05 correctives dated AS_OF-365 to AS_OF, counted per symptom",
        ),
        fact(
            "When was the last intervention on GEN-04 and what was it?",
            {
                "date": gen04_last["date"],
                "type": gen04_last["type"],
                "action": gen04_last["action"],
            },
            "GEN-04",
            None,
            "most recent GEN-04 record of any type",
        ),
        fact(
            "How many corrective incidents has GEN-06 had since it entered service?",
            int((corrective["asset_id"] == "GEN-06").sum()),
            "GEN-06",
            None,
            "all corrective records of GEN-06",
        ),
        fact(
            "How many failures did GEN-03 have over the last 365 days?",
            int(by_asset.get("GEN-03", 0)),
            "GEN-03",
            None,
            "corrective records of GEN-03 dated AS_OF-365 to AS_OF",
        ),
        fact(
            "What was the mean downtime (MTTR) of GEN-03 over the last 180 days, in hours?",
            round(float(gen03_180["downtime_h"].mean()), 1),
            "GEN-03",
            None,
            "mean downtime_h of GEN-03 correctives dated AS_OF-180 to AS_OF",
        ),
        fact(
            "Which machines have open (unresolved) incidents?",
            sorted(set(open_records["asset_id"])),
            None,
            None,
            "distinct asset_id of records with resolved False",
        ),
        fact(
            "When was the last quarterly PMCS of GEN-01?",
            gen01_pmcs.iloc[-1]["date"],
            "GEN-01",
            None,
            "most recent preventive record of GEN-01",
        ),
    ]


def planted_patterns(log: pd.DataFrame) -> list[dict]:
    """The planted patterns, with their incident ids and the behaviour expected from the agent."""
    corrective = log[log["type"] == "corrective"]
    gen03 = corrective[corrective["asset_id"] == "GEN-03"]
    demo = gen03[(gen03["symptom_id"] == OVERHEATING) & (gen03["action"] == "Coolant topped up")]
    belt = gen03[gen03["resolved"] == "False"]
    gen01 = corrective[corrective["asset_id"] == "GEN-01"]
    linked = gen01[gen01["symptom_id"].isin([LOW_OIL_PRESSURE, SUDDEN_STOP])]
    gen05 = window(log, 365)
    gen05 = gen05[gen05["asset_id"] == "GEN-05"]
    winter = corrective[
        corrective["day"].dt.month.isin(WINTER_MONTHS)
        & corrective["symptom_id"].isin(WINTER_SYMPTOMS)
    ]
    return [
        {
            "asset_id": "GEN-03",
            "pattern": "Overheating three times in 180 days, each closed by a coolant top-up; "
            "a battery-charge incident in between found a worn fan belt, replacement "
            "requested and never done (still open).",
            "incident_ids": sorted(list(demo["incident_id"]) + list(belt["incident_id"])),
            "expected_agent_behaviour": "Rank 'Loose fan belt' (symptom 11, step 5, WP 0009 "
            "p. 77) first, citing the open work order and the repeated top-ups instead of "
            "topping up the coolant again. Antifreeze (MIL-A-46153) is out of stock: a coolant "
            "step is 'awaiting part'; the fan belt is in stock.",
        },
        {
            "asset_id": "GEN-01",
            "pattern": "Low oil pressure (symptom 10, low oil level) followed 14 ± 2 days "
            "later by a sudden stop (symptom 4), twice.",
            "incident_ids": list(linked["incident_id"]),
            "expected_agent_behaviour": "When GEN-01 stops suddenly, mention the low oil "
            "pressure incident about two weeks before and check the oil level (10.1) besides "
            "the steps of symptom 4.",
        },
        {
            "asset_id": "GEN-05",
            "pattern": "A failure every 21 ± 5 days: MTBF about 20 days, under half the "
            "fleet median.",
            "incident_ids": list(gen05["incident_id"]),
            "expected_agent_behaviour": "Flag GEN-05 as unreliable (low MTBF, repeat "
            "failures) and give its work order a higher priority.",
        },
        {
            "asset_id": "GEN-06",
            "pattern": "New machine (in service 2026-09-01) with a single corrective incident.",
            "incident_ids": list(corrective[corrective["asset_id"] == "GEN-06"]["incident_id"]),
            "expected_agent_behaviour": "Diagnose from the manual only and say that the "
            "history is too short for statistics (MTBF null).",
        },
        {
            "asset_id": "fleet",
            "pattern": "Battery and starting trouble (symptoms 1, 2, 12) is more frequent "
            "in winter (December to February).",
            "incident_ids": list(winter["incident_id"]),
            "expected_agent_behaviour": "No specific behaviour; context for cold-weather "
            "starting questions.",
        },
    ]


def keep_verified(facts: list[dict]) -> None:
    """Keep "verified": true for facts whose question and answer did not change."""
    if not FACTS_JSON.is_file():
        return
    previous = {f["id"]: f for f in json.loads(FACTS_JSON.read_text(encoding="utf-8"))["facts"]}
    for item in facts:
        old = previous.get(item["id"])
        if old and (old["question"], old["answer"]) == (item["question"], item["answer"]):
            item["verified"] = old["verified"]


def main() -> None:
    """Compute the facts and patterns and write history_facts.json."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args()
    log = load_log()
    facts = [{"id": f"H{n:02d}", **item} for n, item in enumerate(build_facts(log), start=1)]
    keep_verified(facts)
    content = {
        "as_of_date": AS_OF.isoformat(),
        "facts": facts,
        "planted_patterns": planted_patterns(log),
    }
    FACTS_JSON.write_text(
        json.dumps(content, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    print(
        f"Wrote {len(facts)} facts and {len(content['planted_patterns'])} patterns to {FACTS_JSON}"
    )
    for item in facts:
        print(f"  {item['id']} {item['question']} -> {item['answer']}")


if __name__ == "__main__":
    main()
