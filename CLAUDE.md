# Working on this project

These are the instructions Claude Code reads when I work on this repository. A new engineer gets the same file on day one.

## What this is

A small analytics product: governed metrics over field production data, an MCP server that puts them in front of a model, a skill that tells the model how to answer, and an evaluation set that gates every change.

## Rules

- A metric changes in `semantic/metrics.yaml` first, then in `src/field_analytics/metrics.py`, then in `evals/expected.py`. All three in the same commit.
- `evals/expected.py` never imports from `src/`. It is the independent check.
- Anything that arrives from the model is untrusted input. Names are checked against fixed lists. Values go into SQL as parameters.
- Every query goes through `Access`. No tool reads the data file directly.
- Actions create a pending request. Nothing executes without a person.

## Before a change ships

Run `pytest` and `python evals/run_evals.py`. Both must pass. If the skill, a tool description, or the model changed, also run `python evals/run_evals.py --mode claude`.

I read every change before it is merged, whoever or whatever wrote it.
