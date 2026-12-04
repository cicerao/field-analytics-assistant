import json
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import pytest

from evals.expected import expected_value
from field_analytics import config, contracts, deere, fleet, metrics
from field_analytics.access import Access, AccessDenied

MANAGER = Access.for_role("operations_manager")
CHICAGO = ZoneInfo("America/Chicago")


def test_api_time_is_utc_and_the_tables_are_local():
    # 11:00 UTC on September 1 is 06:00 in Chicago, the start of the day shift.
    assert deere.to_local("2026-09-01T11:00:00Z", CHICAGO) == datetime(2026, 9, 1, 6)
    assert deere.to_local("2026-09-01T11:00:00.000Z", CHICAGO) == datetime(2026, 9, 1, 6)


def test_an_interval_is_cut_at_both_shift_changes():
    pieces = deere.split_at_shift_changes(datetime(2026, 9, 10, 16, 30), datetime(2026, 9, 11, 7, 15))
    assert pieces == [
        (datetime(2026, 9, 10, 16, 30), datetime(2026, 9, 10, 18)),
        (datetime(2026, 9, 10, 18), datetime(2026, 9, 11, 6)),
        (datetime(2026, 9, 11, 6), datetime(2026, 9, 11, 7, 15)),
    ]


def test_an_interval_inside_one_shift_is_left_whole():
    start, end = datetime(2026, 9, 10, 7), datetime(2026, 9, 10, 9)
    assert deere.split_at_shift_changes(start, end) == [(start, end)]


def test_committed_tables_are_what_the_responses_produce(tmp_path):
    start, end = datetime(2026, 9, 1, 6, tzinfo=CHICAGO), datetime(2026, 10, 1, 6, tzinfo=CHICAGO)
    report = deere.build_fleet_tables(deere.FixtureSource(), start, end, out_dir=tmp_path)
    assert report["unassigned_machines"] == []
    for name in ("fleet_engine_hours", "fleet_alerts"):
        assert (tmp_path / f"{name}.csv").read_text() == (config.ROOT / "data" / f"{name}.csv").read_text()
        assert contracts.check(name, tmp_path / f"{name}.csv")["ok"]


class FakeApi:
    """Stands in for the HTTP call and records what was asked."""

    def __init__(self, pages):
        self.pages, self.calls = pages, []

    def __call__(self, url, headers):
        self.calls.append((url, headers))
        return self.pages.get(url, {"links": [], "values": []})


def test_api_source_follows_next_page_and_sends_the_token():
    first = "https://equipmentapi.deere.com/isg/equipment?organizationIds=1234&categories=Machine"
    fake = FakeApi({
        first: {"links": [{"rel": "nextPage", "uri": "https://equipmentapi.deere.com/isg/equipment?pageOffset=100"}], "values": [{"principalId": 1}]},
        "https://equipmentapi.deere.com/isg/equipment?pageOffset=100": {"links": [], "values": {"principalId": 2}},
    })
    machines = deere.ApiSource("token-for-test", "1234", fetch=fake).equipment()
    assert [m["principalId"] for m in machines] == [1, 2]  # the second page held one object, not a list
    assert all(h["Authorization"] == "Bearer token-for-test" for _, h in fake.calls)


def test_alerts_are_requested_seven_days_at_a_time():
    fake = FakeApi({})
    start, end = datetime(2026, 9, 1, tzinfo=timezone.utc), datetime(2026, 9, 21, tzinfo=timezone.utc)
    deere.ApiSource("t", "1234", fetch=fake).alerts(900100, start, end)
    assert len(fake.calls) == 3
    assert "startDate=2026-09-08T00%3A00%3A00Z&endDate=2026-09-15T00%3A00%3A00Z" in fake.calls[1][0]
    assert fake.calls[0][1]["Accept"] == deere.AXIOM


def test_a_machine_with_no_site_is_reported_and_left_out(tmp_path):
    class OneStranger(deere.FixtureSource):
        def equipment(self):
            return [{"principalId": 555, "name": "new machine"}]

    start = datetime(2026, 9, 1, 6, tzinfo=CHICAGO)
    report = deere.build_fleet_tables(OneStranger(), start, start, out_dir=tmp_path)
    assert report == {"unassigned_machines": [555], "fleet_engine_hours": 0, "fleet_alerts": 0}


@pytest.mark.parametrize("measure", ["engine_on_hours", "reported_hours", "engine_utilization_pct", "alerts", "high_severity_alerts"])
def test_sql_matches_the_calculation_made_from_the_raw_responses(measure):
    spec = {"measure": measure, "site": "river", "start_day": "2026-09-01", "end_day": "2026-09-30"}
    rows = metrics.query_metric(MANAGER, measure, spec["start_day"], spec["end_day"], site="river")
    assert rows[0]["value"] == pytest.approx(expected_value(spec), abs=0.01)


def test_unreported_time_does_not_count_as_engine_off():
    # A full month has 720 hours per machine. The terminal was off for part of it.
    rows = metrics.query_metric(MANAGER, "reported_hours", "2026-09-01", "2026-09-30", ["machine_id"])
    assert all(r["value"] <= 720 for r in rows) and any(r["value"] < 720 for r in rows)


def test_fleet_metrics_follow_the_same_access_rules():
    north = Access.for_role("north_supervisor")
    assert {r["site"] for r in metrics.query_metric(north, "alerts", "2026-09-01", "2026-09-30", ["site"])} == {"north"}
    with pytest.raises(AccessDenied):
        metrics.query_metric(north, "engine_on_hours", "2026-09-01", "2026-09-30", site="river")
    with pytest.raises(AccessDenied):
        metrics.query_metric(Access.for_role("sales_director"), "alerts", "2026-09-01", "2026-09-30")


def test_responses_keep_the_published_shape():
    values = json.loads((config.DEERE_DIR / "responses" / "hoursOfOperation_900100.json").read_text())["values"]
    assert set(values[0]) == {"links", "startDate", "endDate", "engineState"}
    alert = json.loads((config.DEERE_DIR / "responses" / "alerts_900100.json").read_text())["values"][0]
    assert {"@type", "definition", "id", "time", "color", "severity", "acknowledgementStatus"} <= set(alert)


def test_control_room_puts_machines_that_need_a_look_first():
    board = fleet.control_room(MANAGER, "2026-09-30")
    assert len(board) == 12
    assert board[0]["high_severity_alerts"] == max(m["high_severity_alerts"] for m in board)
    assert {m["site"] for m in fleet.control_room(Access.for_role("north_supervisor"), "2026-09-30")} == {"north"}
