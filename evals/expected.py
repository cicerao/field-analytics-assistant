"""Expected values, computed straight from the raw file in plain Python.

This file shares no code with src/field_analytics/metrics.py on purpose.
If the SQL and this loop disagree, one of them is wrong about the rules in
semantic/metrics.yaml, and the evaluation fails until someone finds out which.
"""
import csv
from datetime import date, datetime, timedelta
from pathlib import Path

DATA_FILE = Path(__file__).resolve().parents[1] / "data" / "machine_hours.csv"


def _production_day(ts: datetime) -> date:
    return (ts - timedelta(days=1)).date() if ts.hour < 6 else ts.date()


def _shift(ts: datetime) -> str:
    return "day" if 6 <= ts.hour < 18 else "night"


def expected_value(spec: dict) -> float:
    start, end = date.fromisoformat(spec["start_day"]), date.fromisoformat(spec["end_day"])
    tons = running = down_min = hours = 0.0
    with DATA_FILE.open() as f:
        for row in csv.DictReader(f):
            ts = datetime.fromisoformat(row["ts"])
            if not (start <= _production_day(ts) <= end):
                continue
            if "site" in spec and row["site"] != spec["site"]:
                continue
            if "machine_id" in spec and row["machine_id"] != spec["machine_id"]:
                continue
            if "shift" in spec and _shift(ts) != spec["shift"]:
                continue
            minutes = int(row["downtime_min"])
            tons += float(row["tons_wet"]) * (1 - float(row["moisture_pct"]) / 100)
            running += (60 - minutes) / 60
            down_min += minutes
            hours += 1
    return {
        "production_tons": tons,
        "output_per_hour": tons / running if running else 0.0,
        "downtime_hours": down_min / 60,
        "utilization_pct": 100 * running / hours if hours else 0.0,
    }[spec["measure"]]
