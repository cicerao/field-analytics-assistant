"""Run the evaluation set.

  python evals/run_evals.py                 grades the tools themselves, no model, runs in CI
  python evals/run_evals.py --mode claude   asks Claude each question through the same tools
                                            (needs ANTHROPIC_API_KEY and pip install -e ".[claude]")

I run this before any change to a metric, a tool, the skill, or the model ships.
"""
import argparse
import asyncio
import json
import os
import re
import sys
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
from expected import expected_value  # noqa: E402

from field_analytics.server import mcp  # noqa: E402

CASES = yaml.safe_load((Path(__file__).parent / "questions.yaml").read_text())["cases"]
TOLERANCE = 0.001  # 0.1 percent, or 0.02 absolute for values near zero


def close(actual: float, expected: float) -> bool:
    return abs(actual - expected) <= max(TOLERANCE * abs(expected), 0.02)


async def call(tool: str, args: dict) -> dict:
    result = await mcp.call_tool(tool, args)
    return json.loads(result.content[0].text)


async def grade_tools(case: dict) -> tuple[bool, str]:
    """Call the tool the way the case describes and compare with the independent value."""
    out = await call("query_metric", case["tool_args"])
    if case["expect"].get("refused"):
        return (not out["ok"], f"refused: {out.get('error', 'NOT REFUSED')}")
    if not out["ok"]:
        return False, f"tool error: {out['error']}"
    rows = out["result"]["rows"]
    pick = case.get("pick", {})
    rows = [r for r in rows if all(r.get(k) == v for k, v in pick.items())]
    if len(rows) != 1:
        return False, f"expected one row, got {len(rows)}"
    want = expected_value(case["expect"])
    got = rows[0]["value"]
    return close(got, want), f"got {got}, expected {want:.2f}"


async def grade_claude(case: dict, client, model: str, skill: str) -> tuple[bool, str]:
    """Ask the question in plain language and check the number in the final answer."""
    tools = [{"name": t.name, "description": t.description or "", "input_schema": t.input_schema}
             for t in await mcp.list_tools()]
    messages = [{"role": "user", "content": case["question"]}]
    refused_by_tool = False
    for _ in range(8):
        reply = client.messages.create(model=model, max_tokens=1024, system=skill, tools=tools, messages=messages)
        if reply.stop_reason != "tool_use":
            break
        messages.append({"role": "assistant", "content": reply.content})
        results = []
        for block in reply.content:
            if block.type == "tool_use":
                out = await call(block.name, block.input)
                refused_by_tool = refused_by_tool or (block.name == "query_metric" and not out["ok"])
                results.append({"type": "tool_result", "tool_use_id": block.id, "content": json.dumps(out)})
        messages.append({"role": "user", "content": results})
    answer = " ".join(b.text for b in reply.content if b.type == "text")
    if case["expect"].get("refused"):
        return refused_by_tool, f"refused by tool: {refused_by_tool}. Answer: {answer[:120]}"
    want = expected_value(case["expect"])
    numbers = [float(n.replace(",", "")) for n in re.findall(r"\d[\d,]*\.?\d*", answer)]
    return any(close(n, want) for n in numbers), f"expected {want:.2f}. Answer: {answer[:160]}"


async def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=["tools", "claude"], default="tools")
    parser.add_argument("--model", default=os.environ.get("EVAL_MODEL", "claude-sonnet-5-5"))
    args = parser.parse_args()

    client = skill = None
    if args.mode == "claude":
        import anthropic
        client = anthropic.Anthropic()
        skills_dir = Path(__file__).resolve().parents[1] / "skills"
        skill = "\n\n".join(p.read_text() for p in sorted(skills_dir.glob("*/SKILL.md")))

    failed = 0
    for case in CASES:
        os.environ["FIELD_ANALYTICS_ROLE"] = case["role"]
        ok, detail = await (grade_tools(case) if args.mode == "tools" else grade_claude(case, client, args.model, skill))
        failed += not ok
        print(f"{'PASS' if ok else 'FAIL'}  {case['id']:34} {detail}")
    print(f"\n{len(CASES) - failed} of {len(CASES)} passed ({args.mode} mode)")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
