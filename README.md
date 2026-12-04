# Field analytics assistant

[![ci](https://github.com/cicerao/field-analytics-assistant/actions/workflows/ci.yml/badge.svg)](https://github.com/cicerao/field-analytics-assistant/actions/workflows/ci.yml)

A small, working example of how I build AI analytics: governed metrics, an MCP server that puts them in front of Claude, skills that tell Claude how to answer, a screen people can use, and an evaluation set that has to pass before any change ships.

New here, or not an engineer? Start with the [plain language guide (PDF)](docs/guide.pdf). It explains what this is, why it exists, and how to use it, with no code.

![The screen: output per hour by site and shift, with what the number covers](docs/screen.png)

The data is synthetic. My production work lives in private company repositories, so I wrote this sample to show the same way of working on numbers I can publish. It covers three subjects I know well: harvesting machines running two shifts across three sites, the telemetry of those machines in the shape of the John Deere Operations Center API, and machine sales through a dealer channel in three regions.

## The problem it solves

People stop using an assistant the first time it gives a number that disagrees with the report they already trust. I've watched two departments bring two different production totals for the same day to the same meeting. The cause was small. The night shift crosses midnight, and one side counted those hours on the next calendar day.

So this project starts with the definition and works outward:

1. `semantic/metrics.yaml` holds one written definition per metric, with an owner.
2. `src/field_analytics/metrics.py` implements each definition once, in SQL.
3. The MCP server serves both the number and the definition, so the model reads the rule before it reports.
4. `evals/expected.py` recomputes every expected value from the raw file with separate code. If the two disagree, the build fails.

## What the business gets

Each piece is here because of something a person in the business feels.

A supervisor gets an answer in the time it takes to ask, with the rule behind the number shown next to it, and without waiting for an analyst.

The screen, the assistant, and the Spark build all read one definition, so a meeting starts from one total.

When the answer calls for action, the person asks for it on the same screen. A maintenance window becomes a pending request, and a person approves it.

The usage log shows what people ask most, so the next thing to build is chosen by use.

A source file that changes without warning stops at the door. Nobody presents a number built on a column that quietly changed its meaning.

The data here is synthetic, so this repository has no results of its own to report. The gains I have measured in real use are in my [Unity Catalog field guide](https://github.com/cicerao/unity-catalog-field-guide/blob/main/guide/03-genai.md).

## How the pieces fit

```mermaid
flowchart LR
    person([Person]) --> front[Screen or Claude]
    front --> tools[MCP tools]
    tools --> access[Access by role]
    tools --> defs[Written definitions]
    access --> sql[Metric SQL]
    defs --> sql
    sql --> data[(Accepted data)]
    source([Source file]) --> contract{Data contract}
    contract -- meets it --> data
    contract -- breaks it --> quarantine[Quarantine and proposed repair]
    quarantine -- a person approves --> data
    tools --> log[Usage log]
    log -- repeated requests --> proposed[Proposed evaluation cases]
    proposed -- a person reviews --> evals[Evaluation set]
    evals -. gates every change .-> tools
```

Two loops keep it healthy. What people ask repeatedly becomes a proposed test, so the next change cannot break what they depend on. A source file that breaks its contract stops at the door, a repair is proposed, and a person decides.

## What is in here

| Path | What it does |
|---|---|
| `semantic/metrics.yaml` | Metric definitions and written rules: production and machine telemetry (by site), dealer sales (by region) |
| `semantic/roles.yaml` | Which sites and regions each role may read, and who may request actions |
| `src/field_analytics/metrics.py` | The metric SQL (DuckDB), with every model supplied argument validated |
| `src/field_analytics/access.py` | Access by role, applied to every query |
| `src/field_analytics/server.py` | The MCP server: five tools over stdio |
| `semantic/contracts.yaml` | The data contract: columns, types, and ranges each source promised |
| `src/field_analytics/contracts.py`, `intake.py` | Check a file against its contract, quarantine it, propose a repair, load it after approval |
| `src/field_analytics/actions.py` | Actions create a pending request. A person approves it |
| `src/field_analytics/assistant.py` | The tool loop that asks Claude, shared by the app and the evaluation set |
| `src/field_analytics/usage.py` | The usage log: what people ask for and what gets refused |
| `src/field_analytics/deere.py` | Reads John Deere Operations Center responses (equipment, hours of operation, alerts) and builds the two fleet tables |
| `data/deere/` | Synthetic API responses in the published shapes, the script that generates them, and the machine to site list |
| `src/field_analytics/fleet.py` | The control room view: one row per machine for one production day |
| `app/app.py`, `app.yaml` | The Streamlit screen, ready to deploy as a Databricks App |
| `skills/` | Three Agent Skills: how Claude should answer on production, on machine telemetry, and on dealer sales, and what it must never do |
| `evals/` | The evaluation set, the independent expected values, the grader, and the script that proposes new cases from usage |
| `docs/guide.pdf` | A plain language guide to the whole thing |
| `databricks/build_gold_production.py` | The same rules in PySpark, writing a Delta table on Databricks |
| `tests/` | Unit tests, access tests, and a parity test between PySpark and the metric layer |
| `CLAUDE.md` | The project instructions Claude Code reads when I work here |

## Run it

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"

pytest                        # 76 tests (the Spark parity test is skipped without PySpark)
python evals/run_evals.py     # 17 evaluation cases, graded against the tools
```

### The screen

```bash
pip install -e ".[dev,app]"
streamlit run app/app.py
```

Pick a role in the sidebar. Without an API key the screen runs with no model: a few selectors call the same tools Claude would, and every result shows what the number covers and how the metric is defined. Set `ANTHROPIC_API_KEY` and the selectors give way to a question box.

To run it as a Databricks App, create an app in your workspace from this repository. `app.yaml` starts the screen and `requirements.txt` lists what Databricks needs to install. To turn on the question box there, add the API key as a secret resource on the app and uncomment the two lines in `app.yaml`.

### Machine telemetry from John Deere Operations Center

![The control room: one row per machine for one production day](docs/control_room.png)

The control room tab reads machine telemetry in the shape the John Deere Operations Center API returns it. I use three resources: equipment, hours of operation, and alerts.

The responses in `data/deere/responses` are synthetic. I generated them from the shapes published at developer.deere.com, and no customer organization was read to build this sample. A customer's machine data belongs to the customer.

```bash
python data/deere/generate_responses.py   # writes the synthetic responses again, same seed, same files
python scripts/pull_deere.py              # builds data/fleet_engine_hours.csv and data/fleet_alerts.csv
```

The API hands you facts about an engine. The supervisor asks about a shift. Four things sit between the two, and each one is a written rule in `semantic/metrics.yaml`:

1. **UTC to local time.** The API answers in UTC. An interval that starts at 11:00 UTC started at 06:00 in Chicago, which is the first minute of the day shift.
2. **Intervals cross shifts.** One engine interval can start on the day shift and end on the night shift. `deere.py` cuts it at 06:00 and 18:00, so each part counts where it happened. This is the same production day rule the production numbers use, which is why the two subjects can sit side by side.
3. **Silence is not a stopped engine.** When the terminal is powered off, the API records nothing. That time counts as neither on nor off. It lowers reported hours and leaves utilization alone.
4. **The API does not know your sites.** `data/deere/machine_sites.csv` says which machine works where, and operations owns it. A machine the API returns with no site is reported and left out, so it never shows up under the wrong supervisor.

The expected values for these metrics are computed from the raw API responses, one minute at a time, and not from the tables built from them. So the evaluation set checks the flattening step too.

To read a real organization, get an access token through the OAuth 2 authorization code flow with scope `eq1`, then:

```bash
export DEERE_ACCESS_TOKEN=...
export DEERE_ORG_ID=...
python scripts/pull_deere.py --live
```

The live path is covered by tests with a stand in for the HTTP call: paging through `nextPage` links, the seven day limit on alert requests, and the token on every request. I have not run it against an organization from this repository. The engine state mapping (1 is on, 0 is off) is the first thing I would confirm when I do, because the public documentation shows the field without listing its values.

### What people ask

Every query is logged with the role, the metric, the grouping, and whether it was refused. The person and the rows are never logged.

```bash
python scripts/top_questions.py
```

The same summary is the second tab of the screen. I read it as a backlog: the view people request most is the next dashboard worth building, and a refusal that keeps repeating is either missing access or a question nobody has defined yet.

### Why did it change

"How much" is half of what people ask. The other half is "why". The `explain_change` tool compares two periods and returns the groups that moved the number most, by site, shift, and machine, or by region, dealer, and product line. The arithmetic is SQL through the same definitions and access rules. Claude reports it and does not compute it. For a rate such as output per hour, the tool says that the changes by group do not add up, so the answer does not pretend they do.

### When a source changes without warning

Every source has a contract in `semantic/contracts.yaml`. Two sample files break it in different ways:

```bash
python scripts/load_source.py machine_hours data/samples/machine_hours_after_upgrade.csv
```

Three columns were renamed by an upgrade. The file goes to quarantine and a rename is proposed. The proposal is applied and the contract is checked again before anyone is asked to approve it:

```bash
python scripts/approve.py <id> approve
```

After approval the file loads, and the rename is recorded in `semantic/source_mappings.yaml`. The next file with the same change loads on its own.

```bash
python scripts/load_source.py machine_hours data/samples/machine_hours_unit_change.csv
```

Here moisture arrives as a fraction where the contract says percent. No rename explains that, so nothing is proposed and the file waits for a person to call the source owner. Add `--with-claude` and Claude proposes the rename instead of the name matcher. Its answer is filtered and checked the same way.

### Tests that grow from what people ask

```bash
python evals/propose_cases.py
```

This reads the usage log, finds requests that repeat and that no evaluation case covers, builds a case for each, and keeps only the ones that pass against the independent calculation. The result is `evals/proposed_cases.yaml`. A person rewords the questions and moves the cases into the evaluation set.

### Claude through MCP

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
pip install -e ".[app]"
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

**The model never picks its own role.** The role is set by whoever starts the server or the session for a person. Every tool call is checked against it, and a request for another site or region is refused out loud, not returned empty. An empty answer looks like "no production", which is worse than a refusal.

**A new subject is a definition, a query, and an access scope.** Dealer sales went in as a block in `metrics.yaml`, one base query, and a `regions` list on the roles. The server, the skills, the screen, and the grader did not need a second code path.

**Model input is untrusted input.** Metric and dimension names are checked against a fixed list before any SQL exists. Dates and sites are bound as parameters. There is a test that sends `site; drop table x` as a dimension.

**Expected values are computed, not typed.** A typed expected value goes stale the day the data changes. Here the grader recomputes each one from the raw file with code that shares nothing with the metric layer.

**The source's shape stops at the door.** Nothing past `deere.py` knows what an Operations Center response looks like. The metric layer reads two flat tables with a contract each. When the API changes, and John Deere is moving machine endpoints to the newer equipment API, one file changes.

**Actions wait for a person.** The assistant can ask for a maintenance window. That writes a pending request and stops. `scripts/approve.py` is the human step.

**A proposal is checked before it is trusted, whoever made it.** A proposed column rename, from the matcher or from Claude, is applied to the file and the contract is run again. A proposed evaluation case has to pass the independent calculation. What fails the check never reaches a person as a recommendation.

**Renames can be proposed. Values cannot.** A column that arrives under a new name is a mapping problem. A column that arrives in another unit is a conversation with the source owner, and the system says so instead of guessing.

**Refusals and bad arguments come back as answers.** The model gets `{"ok": false, "error": "..."}` and can tell the person what happened, instead of the server crashing mid conversation.

## What I would add for production

This is a sample, so a few things are simpler than what I run at work:

- The role would come from the signed in user, which Databricks Apps passes to the app, not from a selector or an environment variable.
- The metric layer would read the Delta gold table through a SQL warehouse, not a CSV through DuckDB.
- The usage log would be a Delta table, and accepted files would land in a bronze table instead of a folder.
- Quarantine and pending requests would raise a ticket for the source owner named in the contract.
- The Operations Center pull would run on a schedule and load only what is new, with the token refreshed from a secret store. Engine hours meter readings and location history would come in next, for service intervals and for the map.

## How this was built

I built it with Claude Code, the way I work every day: I write the definitions and the review rules, Claude Code writes much of the code and tests with me, and I read every line before it is committed. `CLAUDE.md` is the instruction file from that process.

## License

MIT
