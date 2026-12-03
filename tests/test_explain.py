import pytest

from field_analytics import assistant, metrics
from field_analytics.access import Access, AccessDenied

FIRST, SECOND = ("2026-09-01", "2026-09-15"), ("2026-09-16", "2026-09-30")
SALES, OPS = Access.for_role("sales_director"), Access.for_role("operations_manager")


def test_for_a_sum_the_groups_add_up_to_the_total_change():
    out = metrics.explain_change(SALES, "sales_revenue", *FIRST, *SECOND, top=99)
    assert out["additive"] and out["change"] == pytest.approx(out["period_b"]["value"] - out["period_a"]["value"], abs=0.01)
    for dim, rows in out["biggest_movers"].items():
        assert sum(r["change"] for r in rows) == pytest.approx(out["change"], abs=0.1), dim
        assert sum(r["share_of_change_pct"] for r in rows) == pytest.approx(100, abs=0.5), dim


def test_movers_are_ordered_by_size_and_limited():
    rows = metrics.explain_change(SALES, "sales_revenue", *FIRST, *SECOND)["biggest_movers"]["dealer_id"]
    assert len(rows) == 3 and [abs(r["change"]) for r in rows] == sorted((abs(r["change"]) for r in rows), reverse=True)


def test_a_rate_is_flagged_and_carries_no_shares():
    out = metrics.explain_change(OPS, "output_per_hour", *FIRST, *SECOND)
    assert not out["additive"] and "do not add up" in out["notes"][0]
    assert all("share_of_change_pct" not in r for rows in out["biggest_movers"].values() for r in rows)


def test_periods_of_different_length_are_called_out():
    out = metrics.explain_change(OPS, "production_tons", "2026-09-01", "2026-09-10", "2026-09-11", "2026-09-30")
    assert "10 days" in out["notes"][0] and "20" in out["notes"][0]


def test_the_explanation_obeys_the_same_access_rules():
    with pytest.raises(AccessDenied):
        metrics.explain_change(Access.for_role("north_supervisor"), "sales_revenue", *FIRST, *SECOND)
    out = assistant.run_tool("midwest_sales_manager", "explain_change", {
        "metric": "sales_revenue", "start_a": FIRST[0], "end_a": FIRST[1], "start_b": SECOND[0], "end_b": SECOND[1]})
    assert out["ok"] and {r["region"] for r in out["result"]["biggest_movers"]["region"]} == {"midwest"}
