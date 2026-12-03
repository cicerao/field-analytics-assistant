import csv
from datetime import datetime

import pytest

from evals.expected import DATA_FILE, expected_value
from field_analytics import metrics
from field_analytics.access import Access

MANAGER = Access.for_role("operations_manager")


def test_night_shift_hours_after_midnight_stay_on_the_day_the_shift_started():
    # Independent sum: night shift of Sep 10 is 18:00 on the 10th to 06:00 on the 11th.
    start, end = datetime(2026, 9, 10, 18), datetime(2026, 9, 11, 6)
    want = 0.0
    with DATA_FILE.open() as f:
        for row in csv.DictReader(f):
            if start <= datetime.fromisoformat(row["ts"]) < end:
                want += float(row["tons_wet"]) * (1 - float(row["moisture_pct"]) / 100)
    rows = metrics.query_metric(MANAGER, "production_tons", "2026-09-10", "2026-09-10", ["shift"])
    got = {r["shift"]: r["value"] for r in rows}["night"]
    assert got == pytest.approx(want, abs=0.01)


@pytest.mark.parametrize("measure", ["production_tons", "output_per_hour", "downtime_hours", "utilization_pct"])
def test_sql_matches_the_independent_calculation(measure):
    spec = {"measure": measure, "site": "river", "start_day": "2026-09-01", "end_day": "2026-09-30"}
    rows = metrics.query_metric(MANAGER, measure, spec["start_day"], spec["end_day"], site="river")
    assert rows[0]["value"] == pytest.approx(expected_value(spec), abs=0.01)


def test_grouping_adds_up_to_the_total():
    total = metrics.query_metric(MANAGER, "production_tons", "2026-09-01", "2026-09-30")[0]["value"]
    by_site = metrics.query_metric(MANAGER, "production_tons", "2026-09-01", "2026-09-30", ["site"])
    assert sum(r["value"] for r in by_site) == pytest.approx(total, abs=0.05)


@pytest.mark.parametrize("bad", ["site; drop table x", "ts", "1=1"])
def test_unknown_dimension_is_rejected_before_any_sql_runs(bad):
    with pytest.raises(ValueError):
        metrics.query_metric(MANAGER, "production_tons", "2026-09-01", "2026-09-02", [bad])


def test_unknown_metric_and_bad_dates_are_rejected():
    with pytest.raises(ValueError):
        metrics.query_metric(MANAGER, "sum(tons_wet)", "2026-09-01", "2026-09-02")
    with pytest.raises(ValueError):
        metrics.query_metric(MANAGER, "production_tons", "2026-09-05", "2026-09-01")
    with pytest.raises(ValueError):
        metrics.query_metric(MANAGER, "production_tons", "yesterday", "2026-09-01")


def test_every_metric_in_the_yaml_has_sql_and_the_other_way_round():
    in_sql = {m for s in metrics.SUBJECTS.values() for m in s.expressions}
    assert {m["name"] for m in metrics.list_metrics()} == in_sql


def test_yaml_and_sql_agree_on_scope_and_dimensions():
    for name, body in metrics.definitions().items():
        subject = metrics.SUBJECTS[name]
        assert body["scope"] == subject.scope
        assert tuple(body["dimensions"]) == subject.dimensions


SALES = Access.for_role("sales_director")


@pytest.mark.parametrize("measure", ["sales_revenue", "units_sold", "average_selling_price", "discount_rate_pct"])
def test_dealer_sales_sql_matches_the_independent_calculation(measure):
    spec = {"measure": measure, "region": "south", "product_line": "harvester", "start_day": "2026-09-01", "end_day": "2026-09-30"}
    rows = metrics.query_metric(SALES, measure, spec["start_day"], spec["end_day"], ["product_line"], region="south")
    got = {r["product_line"]: r["value"] for r in rows}["harvester"]
    assert got == pytest.approx(expected_value(spec), rel=1e-6, abs=0.01)


def test_a_metric_cannot_be_filtered_by_the_other_subjects_scope():
    with pytest.raises(ValueError):
        metrics.query_metric(SALES, "sales_revenue", "2026-09-01", "2026-09-30", site="north")
    with pytest.raises(ValueError):
        metrics.query_metric(MANAGER, "production_tons", "2026-09-01", "2026-09-30", ["region"])
