"""The metrics, implemented once.

The SQL below follows semantic/metrics.yaml line by line. Arguments that come
from the model are treated as untrusted input: metric and dimension names are
checked against a fixed list, and dates and sites are passed as parameters,
never pasted into the SQL text.
"""
from datetime import date
from functools import lru_cache

import duckdb
import yaml

from .access import Access
from .config import DATA_FILE, METRICS_FILE

DIMENSIONS = ("site", "machine_id", "shift", "production_day")

_EXPRESSIONS = {
    "production_tons": "sum(tons_dry)",
    "output_per_hour": "sum(tons_dry) / nullif(sum(running_hours), 0)",
    "downtime_hours": "sum(downtime_min) / 60.0",
    "utilization_pct": "100.0 * sum(running_hours) / count(*)",
}

# One row per machine per clock hour, with the production day and shift rules applied.
_BASE = """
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


@lru_cache
def definitions() -> dict:
    return yaml.safe_load(METRICS_FILE.read_text())


def list_metrics() -> list[dict]:
    d = definitions()
    return [{"name": name, **body} for name, body in d["metrics"].items()]


def describe_metric(name: str) -> dict:
    d = definitions()
    if name not in d["metrics"]:
        raise ValueError(f"unknown metric: {name!r}. Known metrics: {sorted(d['metrics'])}")
    return {"name": name, **d["metrics"][name], "rules": d["rules"], "dimensions": d["dimensions"]}


def query_metric(
    access: Access,
    metric: str,
    start_day: date | str,
    end_day: date | str,
    group_by: list[str] | None = None,
    site: str | None = None,
) -> list[dict]:
    """Return the metric for production days between start_day and end_day, both included."""
    if metric not in _EXPRESSIONS:
        raise ValueError(f"unknown metric: {metric!r}. Known metrics: {sorted(_EXPRESSIONS)}")
    group_by = list(group_by or [])
    bad = [g for g in group_by if g not in DIMENSIONS]
    if bad:
        raise ValueError(f"unknown dimension(s): {bad}. Known dimensions: {list(DIMENSIONS)}")
    start, end = date.fromisoformat(str(start_day)), date.fromisoformat(str(end_day))
    if end < start:
        raise ValueError("end_day is before start_day")

    sites = access.sites_for(site)
    cols = ", ".join(group_by)
    sql = f"""
        select {cols + ',' if cols else ''} round({_EXPRESSIONS[metric]}, 2) as value
        from ({_BASE})
        where production_day between ? and ?
          and site in ({", ".join("?" for _ in sites)})
        {"group by " + cols if cols else ""}
        {"order by " + cols if cols else ""}
    """
    con = duckdb.connect()
    cur = con.execute(sql, [str(DATA_FILE), start, end, *sites])
    names = [c[0] for c in cur.description]
    rows = [dict(zip(names, r)) for r in cur.fetchall()]
    for r in rows:
        if "production_day" in r:
            r["production_day"] = r["production_day"].isoformat()
    return rows
