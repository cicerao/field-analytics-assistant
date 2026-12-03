import asyncio
import json

from field_analytics import usage
from field_analytics.server import mcp


def call(tool, args):
    return json.loads(asyncio.run(mcp.call_tool(tool, args)).content[0].text)


def test_queries_and_refusals_are_logged_without_rows(monkeypatch):
    monkeypatch.setenv("FIELD_ANALYTICS_ROLE", "north_supervisor")
    call("query_metric", {"metric": "output_per_hour", "start_day": "2026-09-01", "end_day": "2026-09-07", "group_by": ["shift"]})
    call("query_metric", {"metric": "production_tons", "start_day": "2026-09-01", "end_day": "2026-09-07", "site": "river"})
    events = usage.read()
    assert [e["ok"] for e in events] == [True, False]
    assert all(e["role"] == "north_supervisor" and "rows" not in e for e in events)


def test_summary_ranks_what_was_asked_and_what_was_refused(monkeypatch):
    monkeypatch.setenv("FIELD_ANALYTICS_ROLE", "north_supervisor")
    for _ in range(3):
        call("query_metric", {"metric": "output_per_hour", "start_day": "2026-09-01", "end_day": "2026-09-07", "group_by": ["shift"]})
    call("query_metric", {"metric": "downtime_hours", "start_day": "2026-09-01", "end_day": "2026-09-07"})
    call("query_metric", {"metric": "sales_revenue", "start_day": "2026-09-01", "end_day": "2026-09-07"})
    usage.record("question", "north_supervisor", question="Which shift was slower?")
    usage.record("question", "north_supervisor", question="which shift was slower? ")
    summary = usage.summarize(usage.read())
    assert summary["most_requested"][0] == {"view": "output_per_hour by shift", "count": 3}
    assert summary["refusals"][0]["role"] == "north_supervisor" and summary["refusals"][0]["count"] == 1
    assert summary["repeated_questions"] == [{"question": "which shift was slower?", "count": 2}]


def test_logging_can_be_turned_off(monkeypatch):
    monkeypatch.setenv("FIELD_ANALYTICS_LOG", "off")
    usage.record("question", "north_supervisor", question="anything")
    assert usage.read() == []
