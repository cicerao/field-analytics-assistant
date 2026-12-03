# Working on this project

These are the instructions Claude Code reads when I work on this repository. A new engineer gets the same file on day one.

## What this is

A small analytics product: governed metrics over field production and dealer sales data, an MCP server that puts them in front of a model, skills that tell the model how to answer, a Streamlit screen, and an evaluation set that gates every change.

## Rules

- A metric changes in `semantic/metrics.yaml` first, then in `src/field_analytics/metrics.py`, then in `evals/expected.py`. All three in the same commit.
- `evals/expected.py` never imports from `src/`. It is the independent check.
- Anything that arrives from the model is untrusted input. Names are checked against fixed lists. Values go into SQL as parameters.
- Every query goes through `Access`. No tool reads the data file directly.
- Actions create a pending request. Nothing executes without a person.
- A new subject goes in as a block in `semantic/metrics.yaml`, a `Subject` in `metrics.py`, and a scope on the roles. No second code path.
- The usage log records the role and the request. Never the person, never the rows.

## Before a change ships

Run `pytest` and `python evals/run_evals.py`. Both must pass. If a skill, a tool description, or the model changed, also run `python evals/run_evals.py --mode claude`.

I read every change before it is merged, whoever or whatever wrote it.
