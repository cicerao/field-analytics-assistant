"""Turn what people keep asking into proposed evaluation cases.

  python evals/propose_cases.py            reads the usage log, writes evals/proposed_cases.yaml
  python evals/propose_cases.py --min 3    only requests seen at least three times

A request that repeats is a request people depend on, so it should be covered
by a test before the next change ships. This script finds repeated requests
that no case covers yet, builds a case for each, and keeps only the cases
that pass against the independent calculation in expected.py.

It proposes. A person reviews the file, rewords the questions the way people
ask them, and moves the cases into questions.yaml.
"""
import argparse
import os
import sys
from collections import Counter
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
from expected import expected_value  # noqa: E402

from field_analytics import assistant, contracts, metrics, usage  # noqa: E402
from field_analytics.access import Access  # noqa: E402

HERE = Path(__file__).parent
SCOPE_SOURCE = {"site": "machine_hours", "region": "dealer_sales"}


def _request_key(e: dict) -> tuple:
    return (e["role"], e["metric"], e["start_day"], e["end_day"], tuple(e.get("group_by") or ()), e.get("site"), e.get("region"))


def _args_key(role: str, args: dict) -> tuple:
    return (role, args["metric"], args["start_day"], args["end_day"], tuple(args.get("group_by") or ()), args.get("site"), args.get("region"))


def build_case(key: tuple, asked: int) -> tuple[dict | None, str]:
    """Return (case, reason). The case is None when one cannot be built or does not verify."""
    role, metric, start, end, group_by, site, region = key
    subject = metrics.subject_of(metric)
    if subject.day in group_by:
        return None, "grouped by day, which the independent calculation does not cover"

    scope_value = site if subject.scope == "site" else region
    allowed = Access.for_role(role).allowed(subject.scope, scope_value)
    everything = contracts.contract(SCOPE_SOURCE[subject.scope])["columns"][subject.scope]["allowed"]
    expect = {"measure": metric, "start_day": start, "end_day": end}
    if len(allowed) == 1:
        expect[subject.scope] = allowed[0]
    elif set(allowed) != set(everything):
        return None, f"the role reads several but not all {subject.scope}s, which one expected value cannot describe"

    tool_args = {"metric": metric, "start_day": start, "end_day": end}
    if group_by:
        tool_args["group_by"] = list(group_by)
    if scope_value:
        tool_args[subject.scope] = scope_value

    logging = os.environ.get("FIELD_ANALYTICS_LOG")
    os.environ["FIELD_ANALYTICS_LOG"] = "off"  # checking a request is not a person asking it
    try:
        out = assistant.run_tool(role, "query_metric", tool_args)
    finally:
        os.environ.pop("FIELD_ANALYTICS_LOG") if logging is None else os.environ.__setitem__("FIELD_ANALYTICS_LOG", logging)
    if not out["ok"] or not out["result"]["rows"]:
        return None, "the request returns nothing to check"
    row = out["result"]["rows"][0]
    pick = {k: row[k] for k in group_by}
    expect.update(pick)

    want = expected_value(expect)
    if abs(row["value"] - want) > max(0.001 * abs(want), 0.02):
        return None, f"the tool returned {row['value']} and the independent calculation {want:.2f}. Look at this before anything else"

    where = "".join(f" for {k} {v}" for k, v in pick.items())
    scope = f" in the {scope_value} {subject.scope}" if scope_value else ""
    case = {
        "id": "_".join(["usage", metric, *pick.values(), start.replace("-", ""), end.replace("-", "")]).lower(),
        "role": role,
        "question": f"What was {metric.replace('_', ' ')}{where}{scope} from {start} to {end}?",
        "tool_args": tool_args,
        **({"pick": pick} if pick else {}),
        "expect": expect,
        "asked": asked,
    }
    return case, "verified against the independent calculation"


def propose(min_count: int = 2) -> tuple[list[dict], list[tuple]]:
    """Return (cases, skipped) from the usage log."""
    existing = yaml.safe_load((HERE / "questions.yaml").read_text())["cases"]
    covered = {_args_key(c["role"], c["tool_args"]) for c in existing}
    seen = Counter(_request_key(e) for e in usage.read() if e["kind"] == "query" and e["ok"] and "start_day" in e)
    cases, skipped = [], []
    for key, count in seen.most_common():
        if count < min_count or key in covered:
            continue
        case, reason = build_case(key, count)
        (cases.append(case) if case else skipped.append((key, count, reason)))
    return cases, skipped


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--min", type=int, default=2, help="how many times a request must repeat")
    parser.add_argument("--out", default=str(HERE / "proposed_cases.yaml"))
    args = parser.parse_args()

    cases, skipped = propose(args.min)
    for key, count, reason in skipped:
        print(f"skipped ({count}x) {key[1]} {list(key[4])}: {reason}")
    if not cases:
        print("Nothing to propose. Every repeated request is already covered, or the usage log is empty.")
        return
    header = (
        "# Proposed by evals/propose_cases.py from the usage log. Not part of the evaluation set yet.\n"
        "# Review each case, reword the question the way people ask it, drop the 'asked' line,\n"
        "# and move it into questions.yaml.\n\n"
    )
    Path(args.out).write_text(header + yaml.safe_dump({"cases": cases}, sort_keys=False))
    print(f"{len(cases)} case(s) proposed in {args.out}")


if __name__ == "__main__":
    main()
