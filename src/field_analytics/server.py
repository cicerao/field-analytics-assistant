"""MCP server that puts the governed metrics in front of a model.

The role is set by whoever starts the server or the session for a given
person: the FIELD_ANALYTICS_ROLE environment variable for a stdio server,
or current_role for an in-process caller such as the app. The model never
chooses its own role, and every tool call is checked against it.

Run it with:  FIELD_ANALYTICS_ROLE=north_supervisor field-analytics-mcp
"""
import os
from contextvars import ContextVar

from mcp.server.mcpserver import MCPServer

from . import actions, metrics, usage
from .access import Access, AccessDenied

mcp = MCPServer(
    "field-analytics",
    instructions=(
        "Answer questions about field production, machine telemetry, and dealer sales using only these tools. "
        "Read the metric definition before you report a number, and say which "
        "days and which sites or regions the number covers. If a tool returns an "
        "error, tell the person what was refused. Do not guess a value."
    ),
)


current_role: ContextVar[str | None] = ContextVar("current_role", default=None)


def _role() -> str:
    return current_role.get() or os.environ.get("FIELD_ANALYTICS_ROLE", "")


def _access() -> Access:
    return Access.for_role(_role())


def _guard(fn, *args, **kwargs) -> dict:
    """Turn refusals and bad arguments into an answer the model can relay, not a crash."""
    try:
        return {"ok": True, "result": fn(*args, **kwargs)}
    except (AccessDenied, ValueError) as e:
        return {"ok": False, "error": str(e)}


@mcp.tool()
def list_metrics() -> dict:
    """List the metrics this server can answer, with unit, owner, and written definition."""
    return _guard(metrics.list_metrics)


@mcp.tool()
def describe_metric(name: str) -> dict:
    """Return the full definition of one metric, plus the written rules of its subject."""
    return _guard(metrics.describe_metric, name)


@mcp.tool()
def query_metric(
    metric: str,
    start_day: str,
    end_day: str,
    group_by: list[str] | None = None,
    site: str | None = None,
    region: str | None = None,
) -> dict:
    """Query a metric for days from start_day to end_day (YYYY-MM-DD, both included).

    Production metrics are scoped by site and group by: site, machine_id, shift, production_day.
    Fleet hours metrics (engine on hours, utilization) are scoped by site and group by the same four.
    Fleet alert metrics are scoped by site and group by: site, machine_id, severity, production_day.
    Dealer sales metrics are scoped by region and group by: region, dealer_id, product_line, sale_day.
    site or region limits the query to one of them. The caller's role limits what can be read.
    """
    def run() -> dict:
        access = _access()
        scope = metrics.subject_of(metric).scope
        value = site if scope == "site" else region
        rows = metrics.query_metric(access, metric, start_day, end_day, group_by, site, region)
        return {"role": access.role, f"{scope}s_covered": list(access.allowed(scope, value)), "rows": rows}

    out = _guard(run)
    usage.record(
        "query", _role(), metric=metric, start_day=start_day, end_day=end_day, group_by=group_by or [],
        site=site, region=region, ok=out["ok"], error=out.get("error"),
    )
    return out


@mcp.tool()
def explain_change(
    metric: str,
    start_a: str, end_a: str,
    start_b: str, end_b: str,
    site: str | None = None,
    region: str | None = None,
) -> dict:
    """Compare a metric between two periods and return the groups that moved it most.

    Period A is the baseline (start_a to end_a) and period B is the period being explained.
    Use this when someone asks why a number went up or down. Report the movers it returns
    and read its notes. Do not work out contributions yourself.
    """
    out = _guard(lambda: metrics.explain_change(_access(), metric, start_a, end_a, start_b, end_b, site, region))
    usage.record("explain", _role(), metric=metric, site=site, region=region, ok=out["ok"], error=out.get("error"))
    return out


@mcp.tool()
def request_maintenance_window(site: str, machine_id: str, day: str, shift: str, reason: str) -> dict:
    """Ask for a maintenance window on a machine. This creates a pending request.

    Nothing is scheduled until a person approves it. Tell the person the request id
    and that it is waiting for approval.
    """
    return _guard(lambda: actions.request_maintenance_window(_access(), site, machine_id, day, shift, reason))


def main() -> None:
    try:
        _access()  # fail at start, not on the first question, if the role is missing or unknown
    except AccessDenied as e:
        raise SystemExit(f"{e}. Set FIELD_ANALYTICS_ROLE to a role from semantic/roles.yaml.")
    mcp.run()


if __name__ == "__main__":
    main()
