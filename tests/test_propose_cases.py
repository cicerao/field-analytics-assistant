import yaml

from evals import propose_cases
from evals.run_evals import grade_tools
from field_analytics import assistant

SHIFT = {"metric": "downtime_hours", "start_day": "2026-09-01", "end_day": "2026-09-30", "group_by": ["shift"], "site": "river"}


def ask(role, args, times):
    for _ in range(times):
        assistant.run_tool(role, "query_metric", args)


def test_a_repeated_request_becomes_a_case_that_passes_the_grader(monkeypatch):
    monkeypatch.setenv("FIELD_ANALYTICS_LOG", "on")
    ask("operations_manager", SHIFT, 3)
    ask("operations_manager", {**SHIFT, "metric": "utilization_pct"}, 1)   # asked once: not proposed
    cases, _ = propose_cases.propose(min_count=2)
    assert [c["tool_args"]["metric"] for c in cases] == ["downtime_hours"]
    case = cases[0]
    assert case["asked"] == 3 and case["pick"] == {"shift": "day"} and case["expect"]["site"] == "river"
    assert grade_tools(case)[0]


def test_requests_the_evaluation_set_already_covers_are_not_proposed_again(monkeypatch):
    monkeypatch.setenv("FIELD_ANALYTICS_LOG", "on")
    existing = yaml.safe_load((propose_cases.HERE / "questions.yaml").read_text())["cases"][0]
    ask(existing["role"], existing["tool_args"], 5)
    assert propose_cases.propose()[0] == []


def test_a_restricted_role_gets_an_expected_value_for_its_own_scope(monkeypatch):
    monkeypatch.setenv("FIELD_ANALYTICS_LOG", "on")
    ask("midwest_sales_manager", {"metric": "units_sold", "start_day": "2026-09-01", "end_day": "2026-09-30", "group_by": ["product_line"]}, 2)
    case = propose_cases.propose()[0][0]
    assert case["expect"]["region"] == "midwest" and grade_tools(case)[0]


def test_requests_that_cannot_be_checked_are_skipped_with_a_reason(monkeypatch):
    monkeypatch.setenv("FIELD_ANALYTICS_LOG", "on")
    ask("operations_manager", {"metric": "production_tons", "start_day": "2026-09-01", "end_day": "2026-09-03", "group_by": ["production_day"]}, 2)
    cases, skipped = propose_cases.propose()
    assert cases == [] and "grouped by day" in skipped[0][2]
