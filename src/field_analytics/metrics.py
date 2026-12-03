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
from .config import DATA_FILE, METRICS_FILE, SALES_FILE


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
