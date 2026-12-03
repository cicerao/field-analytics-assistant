"""Run the evaluation set.

  python evals/run_evals.py                 grades the tools themselves, no model, runs in CI
  python evals/run_evals.py --mode claude   asks Claude each question through the same tools
                                            (needs ANTHROPIC_API_KEY and pip install -e ".[app]")

I run this before any change to a metric, a tool, a skill, or the model ships.
"""
import argparse
import os
import re
import sys
from pathlib import Path

import yaml

os.environ.setdefault("FIELD_ANALYTICS_LOG", "off")  # evaluation runs are not usage

sys.path.insert(0, str(Path(__file__).resolve().parent))
from expected import expected_value  # noqa: E402

from field_analytics import assistant  # noqa: E402

CASES = yaml.safe_load((Path(__file__).parent / "questions.yaml").read_text())["cases"]
TOLERANCE = 0.001  # 0.1 percent, or 0.02 absolute for values near zero


def close(actual: float, expected: float) -> bool:
    return abs(actual - expected) <= max(TOLERANCE * abs(expected), 0.02)


def grade_tools(case: dict) -> tuple[bool, str]:
    """Call the tool the way the case describes and compare with the independent value."""
    out = assistant.run_tool(case["role"], "query_metric", case["tool_args"])
    if case["expect"].get("refused"):
        return (not out["ok"], f"refused: {out.get('error', 'NOT REFUSED')}")
    if not out["ok"]:
        return False, f"tool error: {out['error']}"
    pick = case.get("pick", {})
    rows = [r for r in out["result"]["rows"] if all(r.get(k) == v for k, v in pick.items())]
    if len(rows) != 1:
        return False, f"expected one row, got {len(rows)}"
    want = expected_value(case["expect"])
    got = rows[0]["value"]
    return close(got, want), f"got {got}, expected {want:.2f}"


def grade_claude(case: dict, client, model: str) -> tuple[bool, str]:
    """Ask the question in plain language and check the number in the final answer."""
    answer = assistant.ask(case["question"], case["role"], client, model)
    if case["expect"].get("refused"):
        return answer.refused, f"refused by tool: {answer.refused}. Answer: {answer.text[:120]}"
    want = expected_value(case["expect"])
    numbers = [float(n.replace(",", "")) for n in re.findall(r"\d[\d,]*\.?\d*", answer.text)]
    # People round. Accept the exact value or the same value rounded to a whole number.
    ok = any(close(n, want) or n == round(want) for n in numbers)
    return ok, f"expected {want:.2f}. Answer: {answer.text[:160]}"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=["tools", "claude"], default="tools")
    parser.add_argument("--model", default=assistant.DEFAULT_MODEL)
    args = parser.parse_args()

    client = None
    if args.mode == "claude":
        import anthropic
        client = anthropic.Anthropic()

    failed = 0
    for case in CASES:
        ok, detail = grade_tools(case) if args.mode == "tools" else grade_claude(case, client, args.model)
        failed += not ok
        print(f"{'PASS' if ok else 'FAIL'}  {case['id']:34} {detail}")
    print(f"\n{len(CASES) - failed} of {len(CASES)} passed ({args.mode} mode)")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
