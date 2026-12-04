"""The control room view: one row per machine for one production day.

Every number comes from query_metric, so the definitions and the access
rules are the ones every other answer uses.
"""
from .access import Access
from .metrics import query_metric

COLUMNS = ("engine_on_hours", "reported_hours", "engine_utilization_pct", "alerts", "high_severity_alerts")


def control_room(access: Access, day: str, site: str | None = None) -> list[dict]:
    machines: dict[tuple, dict] = {}
    for metric in COLUMNS:
        for row in query_metric(access, metric, day, day, ["site", "machine_id"], site):
            key = (row["site"], row["machine_id"])
            machines.setdefault(key, {"site": key[0], "machine_id": key[1], **{c: 0 for c in COLUMNS}})[metric] = row["value"]
    # Machines that need a look come first: high severity alerts, then the lowest utilization.
    return sorted(machines.values(), key=lambda m: (-m["high_severity_alerts"], m["engine_utilization_pct"]))
