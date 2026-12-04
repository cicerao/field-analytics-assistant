"""Expected values, computed straight from the raw files in plain Python.

For the fleet metrics the raw files are the Operations Center API responses,
not the tables built from them, so the flattening step is checked too.

This file shares no code with src/field_analytics/metrics.py on purpose.
If the SQL and these loops disagree, one of them is wrong about the rules in
semantic/metrics.yaml, and the evaluation fails until someone finds out which.
"""
import csv
import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

DATA = Path(__file__).resolve().parents[1] / "data"
DATA_FILE = DATA / "machine_hours.csv"
SALES_FILE = DATA / "dealer_sales.csv"

DEERE = DATA / "deere"
LOCAL_OFFSET = timedelta(hours=-5)  # America/Chicago in September, typed here and not read from the metric layer

PRODUCTION = {"production_tons", "output_per_hour", "downtime_hours", "utilization_pct"}
FLEET_HOURS = {"engine_on_hours", "reported_hours", "engine_utilization_pct"}
FLEET_ALERTS = {"alerts", "high_severity_alerts"}


def _production_day(ts: datetime) -> date:
    return (ts - timedelta(days=1)).date() if ts.hour < 6 else ts.date()


def _shift(ts: datetime) -> str:
    return "day" if 6 <= ts.hour < 18 else "night"


def _production(spec: dict, start: date, end: date) -> float:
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


def _dealer_sales(spec: dict, start: date, end: date) -> float:
    units = gross = net = 0.0
    with SALES_FILE.open() as f:
        for row in csv.DictReader(f):
            if not (start <= date.fromisoformat(row["sale_date"]) <= end):
                continue
            if any(k in spec and row[k] != spec[k] for k in ("region", "dealer_id", "product_line")):
                continue
            g = int(row["units"]) * float(row["list_price"])
            units += int(row["units"])
            gross += g
            net += g * (1 - float(row["discount_pct"]) / 100)
    return {
        "sales_revenue": net,
        "units_sold": units,
        "average_selling_price": net / units if units else 0.0,
        "discount_rate_pct": 100 * (gross - net) / gross if gross else 0.0,
    }[spec["measure"]]


def _local(stamp: str) -> datetime:
    return datetime.fromisoformat(stamp.replace("Z", "+00:00")).astimezone(timezone(LOCAL_OFFSET)).replace(tzinfo=None)


def _fleet_machines(spec: dict):
    with (DEERE / "machine_sites.csv").open() as f:
        for row in csv.DictReader(f):
            if "site" in spec and row["site"] != spec["site"]:
                continue
            if "machine_id" in spec and row["machine_id"] != spec["machine_id"]:
                continue
            yield row["principal_id"]


def _fleet_hours(spec: dict, start: date, end: date) -> float:
    """Straight from the API responses, one minute at a time. No interval is ever cut here."""
    on = reported = 0
    for pid in _fleet_machines(spec):
        for interval in json.loads((DEERE / "responses" / f"hoursOfOperation_{pid}.json").read_text())["values"]:
            minute, stop = _local(interval["startDate"]), _local(interval["endDate"])
            while minute < stop:
                if start <= _production_day(minute) <= end and spec.get("shift", _shift(minute)) == _shift(minute):
                    reported += 1
                    on += interval["engineState"] == 1
                minute += timedelta(minutes=1)
    return {
        "engine_on_hours": on / 60,
        "reported_hours": reported / 60,
        "engine_utilization_pct": 100 * on / reported if reported else 0.0,
    }[spec["measure"]]


def _fleet_alerts(spec: dict, start: date, end: date) -> float:
    total = high = 0
    for pid in _fleet_machines(spec):
        for alert in json.loads((DEERE / "responses" / f"alerts_{pid}.json").read_text())["values"]:
            if not (start <= _production_day(_local(alert["time"])) <= end):
                continue
            if "severity" in spec and alert["severity"] != spec["severity"]:
                continue
            total += 1
            high += alert["severity"] == "HIGH"
    return {"alerts": total, "high_severity_alerts": high}[spec["measure"]]


def expected_value(spec: dict) -> float:
    start, end = date.fromisoformat(spec["start_day"]), date.fromisoformat(spec["end_day"])
    measure = spec["measure"]
    fn = (_production if measure in PRODUCTION else _fleet_hours if measure in FLEET_HOURS
          else _fleet_alerts if measure in FLEET_ALERTS else _dealer_sales)
    return fn(spec, start, end)
