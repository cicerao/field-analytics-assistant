# Working on this project

These are the instructions Claude Code reads when I work on this repository. A new engineer gets the same file on day one.

## What this is

A small analytics product: governed metrics over field production, machine telemetry, and dealer sales data, an MCP server that puts them in front of a model, skills that tell the model how to answer, a Streamlit screen, and an evaluation set that gates every change.

## Rules

- A metric changes in `semantic/metrics.yaml` first, then in `src/field_analytics/metrics.py`, then in `evals/expected.py`. All three in the same commit.
- `evals/expected.py` never imports from `src/`. It is the independent check.
- Anything that arrives from the model is untrusted input. Names are checked against fixed lists. Values go into SQL as parameters.
- Every query goes through `Access`. No tool reads the data file directly.
- Actions create a pending request. Nothing executes without a person.
- A new subject goes in as a block in `semantic/metrics.yaml`, a `Subject` in `metrics.py`, and a scope on the roles. No second code path.
- The usage log records the role and the request. Never the person, never the rows.
- A source column changes in `semantic/contracts.yaml` first. No file reaches a metric without passing its contract.
- A proposal, from code or from a model, is validated before a person sees it as a recommendation. Model replies are filtered as untrusted input.
- Only `deere.py` knows the shape of an Operations Center response. Everything after it reads the two fleet tables.
- The files in `data/deere/responses` are synthetic. Never commit a response from a real organization.
- `explain_change` gets every number from `query_metric`. The model narrates. It does not calculate.

## Before a change ships

Run `pytest` and `python evals/run_evals.py`. Both must pass. If a skill, a tool description, or the model changed, also run `python evals/run_evals.py --mode claude`.

I read every change before it is merged, whoever or whatever wrote it.
