import asyncio
import json

import pytest

from field_analytics import actions, metrics
from field_analytics.access import Access, AccessDenied
from field_analytics.server import mcp


def call(tool, args):
    return json.loads(asyncio.run(mcp.call_tool(tool, args)).content[0].text)


def test_role_limits_the_sites_a_query_reads():
    supervisor = Access.for_role("north_supervisor")
    rows = metrics.query_metric(supervisor, "production_tons", "2026-09-01", "2026-09-07", ["site"])
    assert [r["site"] for r in rows] == ["north"]


def test_asking_for_another_site_is_refused_not_emptied():
    with pytest.raises(AccessDenied):
        metrics.query_metric(Access.for_role("north_supervisor"), "production_tons", "2026-09-01", "2026-09-07", site="river")


def test_unknown_role_is_refused():
    with pytest.raises(AccessDenied):
        Access.for_role("")


def test_server_returns_the_refusal_as_an_answer(monkeypatch):
    monkeypatch.setenv("FIELD_ANALYTICS_ROLE", "north_supervisor")
    out = call("query_metric", {"metric": "production_tons", "start_day": "2026-09-01", "end_day": "2026-09-07", "site": "river"})
    assert out["ok"] is False and "cannot read site" in out["error"]


def test_server_says_which_sites_a_number_covers(monkeypatch):
    monkeypatch.setenv("FIELD_ANALYTICS_ROLE", "north_supervisor")
    out = call("query_metric", {"metric": "production_tons", "start_day": "2026-09-01", "end_day": "2026-09-07"})
    assert out["ok"] and out["result"]["sites_covered"] == ["north"]


def test_server_exposes_the_five_tools():
    names = {t.name for t in asyncio.run(mcp.list_tools())}
    assert names == {"list_metrics", "describe_metric", "query_metric", "explain_change", "request_maintenance_window"}


def test_an_action_only_creates_a_pending_request(tmp_path, monkeypatch):
    monkeypatch.setattr(actions, "PENDING_DIR", tmp_path)
    req = actions.request_maintenance_window(Access.for_role("north_supervisor"), "north", "H02", "2026-10-02", "night", "hydraulic leak")
    saved = json.loads((tmp_path / f"{req['id']}.json").read_text())
    assert saved["status"] == "pending_approval"


def test_a_read_only_role_cannot_request_actions(tmp_path, monkeypatch):
    monkeypatch.setattr(actions, "PENDING_DIR", tmp_path)
    with pytest.raises(AccessDenied):
        actions.request_maintenance_window(Access.for_role("analyst_river"), "river", "H07", "2026-10-02", "day", "check")
    assert list(tmp_path.iterdir()) == []


def test_a_role_without_regions_cannot_read_dealer_sales():
    with pytest.raises(AccessDenied):
        metrics.query_metric(Access.for_role("operations_manager"), "sales_revenue", "2026-09-01", "2026-09-30")


def test_a_sales_role_cannot_read_production():
    with pytest.raises(AccessDenied):
        metrics.query_metric(Access.for_role("sales_director"), "production_tons", "2026-09-01", "2026-09-30")


def test_regional_manager_reads_only_their_region(monkeypatch):
    monkeypatch.setenv("FIELD_ANALYTICS_ROLE", "midwest_sales_manager")
    out = call("query_metric", {"metric": "sales_revenue", "start_day": "2026-09-01", "end_day": "2026-09-30", "group_by": ["region"]})
    assert out["ok"] and out["result"]["regions_covered"] == ["midwest"]
    assert [r["region"] for r in out["result"]["rows"]] == ["midwest"]
    refused = call("query_metric", {"metric": "sales_revenue", "start_day": "2026-09-01", "end_day": "2026-09-30", "region": "south"})
    assert refused["ok"] is False
