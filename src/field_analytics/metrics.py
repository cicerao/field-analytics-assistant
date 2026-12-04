"""The metrics, implemented once.

The SQL below follows semantic/metrics.yaml line by line. Arguments that come
from the model are treated as untrusted input: metric and dimension names are
checked against a fixed list, and dates and scope values are passed as
parameters, never pasted into the SQL text.
"""
from dataclasses import dataclass
from datetime import date
from functools import lru_cache
from pathlib import Path

import duckdb
import yaml

from .access import Access
from .config import DATA_FILE, FLEET_ALERTS_FILE, FLEET_HOURS_FILE, METRICS_FILE, SALES_FILE


@dataclass(frozen=True)
class Subject:
    name: str
    file: Path
    scope: str          # the column access is granted on
    day: str            # the column date filters apply to
    dimensions: tuple[str, ...]
    base: str           # one row per grain, with the subject's rules applied
    expressions: dict[str, str]


# One row per machine per clock hour, with the production day and shift rules applied.
_PRODUCTION = """
    select
        site,
        machine_id,
        cast(ts - interval 6 hour as date)                             as production_day,
        case when hour(ts) >= 6 and hour(ts) < 18 then 'day' else 'night' end as shift,
        tons_wet * (1 - moisture_pct / 100.0)                          as tons_dry,
        downtime_min,
        (60 - downtime_min) / 60.0                                     as running_hours
    from read_csv(?, header = true, columns = {
        'ts': 'timestamp', 'site': 'varchar', 'machine_id': 'varchar',
        'tons_wet': 'double', 'moisture_pct': 'double', 'downtime_min': 'integer'})
"""

# One row per dealer, product line, and invoice day, with gross and net revenue.
_DEALER_SALES = """
    select
        region,
        dealer_id,
        product_line,
        sale_date                                        as sale_day,
        units,
        units * list_price                               as gross_revenue,
        units * list_price * (1 - discount_pct / 100.0)  as net_revenue
    from read_csv(?, header = true, columns = {
        'sale_date': 'date', 'region': 'varchar', 'dealer_id': 'varchar', 'product_line': 'varchar',
        'units': 'integer', 'list_price': 'double', 'discount_pct': 'double'})
"""

# One row per piece of an engine interval. deere.py already cut the intervals at
# 06:00 and 18:00 local time, so start_ts alone decides the day and the shift.
_FLEET_HOURS = """
    select
        site,
        machine_id,
        cast(start_ts - interval 6 hour as date)                                      as production_day,
        case when hour(start_ts) >= 6 and hour(start_ts) < 18 then 'day' else 'night' end as shift,
        epoch(end_ts - start_ts) / 3600.0                                             as reported_hours,
        case when engine_state = 1 then epoch(end_ts - start_ts) / 3600.0 else 0 end  as on_hours
    from read_csv(?, header = true, columns = {
        'start_ts': 'timestamp', 'end_ts': 'timestamp', 'site': 'varchar', 'machine_id': 'varchar',
        'principal_id': 'bigint', 'engine_state': 'integer'})
"""

# One row per alert a machine raised.
_FLEET_ALERTS = """
    select
        site,
        machine_id,
        severity,
        cast(ts - interval 6 hour as date) as production_day
    from read_csv(?, header = true, columns = {
        'alert_id': 'varchar', 'ts': 'timestamp', 'site': 'varchar', 'machine_id': 'varchar', 'principal_id': 'bigint',
        'severity': 'varchar', 'color': 'varchar', 'code': 'varchar', 'description': 'varchar', 'occurrences': 'integer'})
"""

SUBJECTS = {
    s.name: s
    for s in (
        Subject(
            "production", DATA_FILE, "site", "production_day",
            ("site", "machine_id", "shift", "production_day"), _PRODUCTION,
            {
                "production_tons": "sum(tons_dry)",
                "output_per_hour": "sum(tons_dry) / nullif(sum(running_hours), 0)",
                "downtime_hours": "sum(downtime_min) / 60.0",
                "utilization_pct": "100.0 * sum(running_hours) / count(*)",
            },
        ),
        Subject(
            "dealer_sales", SALES_FILE, "region", "sale_day",
            ("region", "dealer_id", "product_line", "sale_day"), _DEALER_SALES,
            {
                "sales_revenue": "sum(net_revenue)",
                "units_sold": "sum(units)",
                "average_selling_price": "sum(net_revenue) / nullif(sum(units), 0)",
                "discount_rate_pct": "100.0 * (sum(gross_revenue) - sum(net_revenue)) / nullif(sum(gross_revenue), 0)",
            },
        ),
        Subject(
            "fleet_hours", FLEET_HOURS_FILE, "site", "production_day",
            ("site", "machine_id", "shift", "production_day"), _FLEET_HOURS,
            {
                "engine_on_hours": "sum(on_hours)",
                "reported_hours": "sum(reported_hours)",
                "engine_utilization_pct": "100.0 * sum(on_hours) / nullif(sum(reported_hours), 0)",
            },
        ),
        Subject(
            "fleet_alerts", FLEET_ALERTS_FILE, "site", "production_day",
            ("site", "machine_id", "severity", "production_day"), _FLEET_ALERTS,
            {
                "alerts": "count(*)",
                "high_severity_alerts": "count(*) filter (where severity = 'HIGH')",
            },
        ),
    )
}


def subject_of(metric: str) -> Subject:
    for s in SUBJECTS.values():
        if metric in s.expressions:
            return s
    known = sorted(m for s in SUBJECTS.values() for m in s.expressions)
    raise ValueError(f"unknown metric: {metric!r}. Known metrics: {known}")


@lru_cache
def definitions() -> dict:
    return yaml.safe_load(METRICS_FILE.read_text())["subjects"]


def list_metrics() -> list[dict]:
    return [
        {"name": name, "subject": subject, "scope": body["scope"], **m}
        for subject, body in definitions().items()
        for name, m in body["metrics"].items()
    ]


def describe_metric(name: str) -> dict:
    s = subject_of(name)
    body = definitions()[s.name]
    first, last = duckdb.connect().execute(f"select min({s.day}), max({s.day}) from ({s.base})", [str(s.file)]).fetchone()
    return {"name": name, "subject": s.name, **body["metrics"][name],
            "rules": body["rules"], "dimensions": body["dimensions"], "scope": body["scope"],
            "days_available": {"from": first.isoformat(), "to": last.isoformat()}}


def query_metric(
    access: Access,
    metric: str,
    start_day: date | str,
    end_day: date | str,
    group_by: list[str] | None = None,
    site: str | None = None,
    region: str | None = None,
) -> list[dict]:
    """Return the metric for days between start_day and end_day, both included."""
    s = subject_of(metric)
    filters = {"site": site, "region": region}
    other = next(k for k in filters if k != s.scope)
    if filters[other] is not None:
        raise ValueError(f"{metric} is scoped by {s.scope}, not by {other}")
    group_by = list(group_by or [])
    bad = [g for g in group_by if g not in s.dimensions]
    if bad:
        raise ValueError(f"unknown dimension(s) for {metric}: {bad}. Known dimensions: {list(s.dimensions)}")
    start, end = date.fromisoformat(str(start_day)), date.fromisoformat(str(end_day))
    if end < start:
        raise ValueError("end_day is before start_day")

    allowed = access.allowed(s.scope, filters[s.scope])
    cols = ", ".join(group_by)
    sql = f"""
        select {cols + ',' if cols else ''} round({s.expressions[metric]}, 2) as value
        from ({s.base})
        where {s.day} between ? and ?
          and {s.scope} in ({", ".join("?" for _ in allowed)})
        {"group by " + cols if cols else ""}
        {"order by " + cols if cols else ""}
    """
    cur = duckdb.connect().execute(sql, [str(s.file), start, end, *allowed])
    names = [c[0] for c in cur.description]
    rows = [dict(zip(names, r)) for r in cur.fetchall()]
    for r in rows:
        if s.day in r:
            r[s.day] = r[s.day].isoformat()
    return rows


# Metrics that are sums. Their change between two periods splits cleanly across groups.
# Rates and averages do not: a site can improve on every shift and still drop overall.
ADDITIVE = {"production_tons", "downtime_hours", "sales_revenue", "units_sold",
            "engine_on_hours", "reported_hours", "alerts", "high_severity_alerts"}


def explain_change(
    access: Access,
    metric: str,
    start_a: str, end_a: str,
    start_b: str, end_b: str,
    site: str | None = None,
    region: str | None = None,
    top: int = 3,
) -> dict:
    """Compare a metric between period A and period B and show where the change came from.

    Every number comes from query_metric, so the access rules and definitions
    are the same ones every other answer uses. The model narrates this result.
    It does not compute it.
    """
    s = subject_of(metric)

    def value(start, end, group_by=None):
        return query_metric(access, metric, start, end, group_by, site, region)

    a, b = value(start_a, end_a)[0]["value"] or 0.0, value(start_b, end_b)[0]["value"] or 0.0
    change = round(b - a, 2)
    additive = metric in ADDITIVE
    by_dimension = {}
    for dim in (d for d in s.dimensions if d != s.day):
        in_a = {r[dim]: r["value"] or 0.0 for r in value(start_a, end_a, [dim])}
        in_b = {r[dim]: r["value"] or 0.0 for r in value(start_b, end_b, [dim])}
        rows = []
        for key in sorted(set(in_a) | set(in_b)):
            delta = round(in_b.get(key, 0.0) - in_a.get(key, 0.0), 2)
            row = {dim: key, "period_a": in_a.get(key, 0.0), "period_b": in_b.get(key, 0.0), "change": delta}
            if additive and change:
                row["share_of_change_pct"] = round(100 * delta / change, 1)
            rows.append(row)
        by_dimension[dim] = sorted(rows, key=lambda r: -abs(r["change"]))[:top]

    days_a = (date.fromisoformat(end_a) - date.fromisoformat(start_a)).days + 1
    days_b = (date.fromisoformat(end_b) - date.fromisoformat(start_b)).days + 1
    notes = []
    if additive and days_a != days_b:
        notes.append(f"Period A has {days_a} days and period B has {days_b}. Part of the change is the length of the period.")
    if additive and any(r.get("share_of_change_pct", 0) > 100 or r.get("share_of_change_pct", 0) < 0 for rows in by_dimension.values() for r in rows):
        notes.append("Some groups moved against the total, so a share can be above 100 or negative. The shares still add up to 100.")
    if not additive:
        notes.append("This metric is a rate, so the changes by group do not add up to the total change. Read each group on its own.")
    return {
        "metric": metric,
        "unit": definitions()[s.name]["metrics"][metric]["unit"],
        "period_a": {"start": start_a, "end": end_a, "value": a},
        "period_b": {"start": start_b, "end": end_b, "value": b},
        "change": change,
        "change_pct": round(100 * change / a, 1) if a else None,
        "additive": additive,
        "biggest_movers": by_dimension,
        "notes": notes,
    }
