"""MCP server that puts the governed metrics in front of a model.

The role comes from the FIELD_ANALYTICS_ROLE environment variable, set by
whoever launches the server for a given person. The model never chooses its
own role, and every tool call is checked against it.

Run it with:  FIELD_ANALYTICS_ROLE=north_supervisor field-analytics-mcp
"""
import os

from mcp.server.mcpserver import MCPServer

from . import actions, metrics
from .access import Access, AccessDenied

mcp = MCPServer(
    "field-analytics",
    instructions=(
        "Answer questions about field production using only these tools. "
        "Read the metric definition before you report a number, and say which "
        "production days and sites the number covers. If a tool returns an "
        "error, tell the person what was refused. Do not guess a value."
    ),
)


def _access() -> Access:
    return Access.for_role(os.environ.get("FIELD_ANALYTICS_ROLE", ""))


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
    """Return the full definition of one metric, plus the production day, shift, and tonnage rules."""
    return _guard(metrics.describe_metric, name)


@mcp.tool()
def query_metric(
    metric: str,
    start_day: str,
    end_day: str,
    group_by: list[str] | None = None,
    site: str | None = None,
) -> dict:
    """Query a metric for production days from start_day to end_day (YYYY-MM-DD, both included).

    group_by accepts any of: site, machine_id, shift, production_day.
    site limits the query to one site. The caller's role limits which sites can be read.
    """
    return _guard(lambda: {
        "role": _access().role,
        "sites_covered": list(_access().sites_for(site)),
        "rows": metrics.query_metric(_access(), metric, start_day, end_day, group_by, site),
    })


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
