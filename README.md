# Field analytics assistant

A small, working example of how I build AI analytics: governed metrics, an MCP server that puts them in front of Claude, a skill that tells Claude how to answer, and an evaluation set that has to pass before any change ships.

The data is synthetic. My production work lives in private company repositories, so I wrote this sample to show the same way of working on numbers I can publish. The setting is one I know well: harvesting machines running two shifts across three sites.

## The problem it solves

People stop using an assistant the first time it gives a number that disagrees with the report they already trust. I've watched two departments bring two different production totals for the same day to the same meeting. The cause was small. The night shift crosses midnight, and one side counted those hours on the next calendar day.

So this project starts with the definition and works outward:

1. `semantic/metrics.yaml` holds one written definition per metric, with an owner.
2. `src/field_analytics/metrics.py` implements each definition once, in SQL.
3. The MCP server serves both the number and the definition, so the model reads the rule before it reports.
4. `evals/expected.py` recomputes every expected value from the raw file with separate code. If the two disagree, the build fails.

## What is in here

| Path | What it does |
|---|---|
| `semantic/metrics.yaml` | Metric definitions and the rules for production day, shift, and dry tons |
| `semantic/roles.yaml` | Which sites each role may read, and who may request actions |
| `src/field_analytics/metrics.py` | The metric SQL (DuckDB), with every model supplied argument validated |
| `src/field_analytics/access.py` | Access by role, applied to every query |
| `src/field_analytics/server.py` | The MCP server: four tools over stdio |
| `src/field_analytics/actions.py` | Actions create a pending request. A person approves it |
| `skills/production-analyst/SKILL.md` | The Agent Skill: how Claude should answer, and what it must never do |
| `evals/` | The evaluation set, the independent expected values, and the grader |
| `databricks/build_gold_production.py` | The same rules in PySpark, writing a Delta table on Databricks |
| `tests/` | Unit tests, access tests, and a parity test between PySpark and the metric layer |
| `CLAUDE.md` | The project instructions Claude Code reads when I work here |

## Run it

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"

pytest                        # 20 tests (the Spark parity test is skipped without PySpark)
python evals/run_evals.py     # the evaluation set, graded against the tools
```

To ask questions in plain language, connect the server to Claude Desktop or Claude Code:

```json
{
  "mcpServers": {
    "field-analytics": {
      "command": "field-analytics-mcp",
      "env": { "FIELD_ANALYTICS_ROLE": "north_supervisor" }
    }
  }
}
```

Then try "What was output per hour by shift in September?" As `north_supervisor` you get the north site only, and the answer says so. Ask about the river site and the tool refuses.

To grade Claude's own answers instead of the tools:

```bash
pip install -e ".[claude]"
export ANTHROPIC_API_KEY=...
python evals/run_evals.py --mode claude
```

To build the gold table with PySpark locally (needs Java):

```bash
pip install -e ".[spark]"
python databricks/build_gold_production.py
```

On Databricks, import the same file as a notebook. It writes `main.field.gold_production` as a Delta table.

## Decisions I would defend in a review

**The model never picks its own role.** The role is set by whoever launches the server for a person. Every tool call is checked against it, and a request for another site is refused out loud, not returned empty. An empty answer looks like "no production", which is worse than a refusal.

**Model input is untrusted input.** Metric and dimension names are checked against a fixed list before any SQL exists. Dates and sites are bound as parameters. There is a test that sends `site; drop table x` as a dimension.

**Expected values are computed, not typed.** A typed expected value goes stale the day the data changes. Here the grader recomputes each one from the raw file with code that shares nothing with the metric layer.

**Actions wait for a person.** The assistant can ask for a maintenance window. That writes a pending request and stops. `scripts/approve.py` is the human step.

**Refusals and bad arguments come back as answers.** The model gets `{"ok": false, "error": "..."}` and can tell the person what happened, instead of the server crashing mid conversation.

## What I would add for production

This is a sample, so a few things are simpler than what I run at work:

- The role would come from the company's identity provider, not an environment variable.
- The metric layer would read the Delta gold table through a SQL warehouse, not a CSV through DuckDB.
- Questions people ask would be logged and reviewed. What gets asked often tells you which screen or dashboard to build next.
- The evaluation set would grow from those real questions.

## How this was built

I built it with Claude Code, the way I work every day: I write the definitions and the review rules, Claude Code writes much of the code and tests with me, and I read every line before it is committed. `CLAUDE.md` is the instruction file from that process.

## License

MIT
