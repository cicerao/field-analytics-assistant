"""Check a source file against its data contract, and propose a repair when a column was renamed.

Two rules hold this together:

1. A proposal is only a proposal. Whoever makes it, a name matcher or Claude,
   the proposed mapping is applied to the file and the contract is checked
   again. A proposal that does not make the file pass is reported as such.
2. Renames can be proposed. Values cannot. If a column arrives in another
   unit or outside its range, no mapping fixes that, and a person has to
   talk to the source owner.
"""
import csv
import json
from datetime import date, datetime
from difflib import SequenceMatcher
from pathlib import Path

import yaml

from . import config

_PARSERS = {
    "timestamp": datetime.fromisoformat,
    "date": date.fromisoformat,
    "number": float,
    "integer": int,
    "text": str,
}


def contract(source: str) -> dict:
    sources = yaml.safe_load(config.CONTRACTS_FILE.read_text())["sources"]
    if source not in sources:
        raise ValueError(f"no contract for source {source!r}. Known sources: {sorted(sources)}")
    return sources[source]


def _read(path: Path, mapping: dict[str, str] | None) -> tuple[list[str], list[dict]]:
    """Read the file and rename incoming columns to their contract names."""
    mapping = mapping or {}
    with Path(path).open(newline="") as f:
        reader = csv.DictReader(f)
        header = [mapping.get(c, c) for c in reader.fieldnames or []]
        rows = [{mapping.get(k, k): v for k, v in row.items()} for row in reader]
    return header, rows


def _value_problem(value: str, rule: dict) -> str | None:
    try:
        parsed = _PARSERS[rule["type"]](value)
    except (ValueError, TypeError):
        return f"{value!r} is not a {rule['type']}"
    if "allowed" in rule and parsed not in rule["allowed"]:
        return f"{value!r} is not one of {rule['allowed']}"
    if "min" in rule and parsed < rule["min"]:
        return f"{value} is below the minimum {rule['min']}"
    if "max" in rule and parsed > rule["max"]:
        return f"{value} is above the maximum {rule['max']}"
    return None


def check(source: str, path: Path, mapping: dict[str, str] | None = None) -> dict:
    """Return {"ok", "rows", "problems"}. A problem names the column and shows the first bad value."""
    columns = contract(source)["columns"]
    header, rows = _read(path, mapping)
    problems = [{"kind": "missing_column", "column": c, "detail": "the contract requires this column"}
                for c in columns if c not in header]
    problems += [{"kind": "unexpected_column", "column": c, "detail": "the contract does not know this column"}
                 for c in header if c not in columns]
    for name, rule in columns.items():
        if name not in header:
            continue
        bad = [(i, p) for i, row in enumerate(rows, start=2) if (p := _value_problem(row[name], rule))]
        if bad:
            line, first = bad[0]
            problems.append({"kind": "bad_values", "column": name, "detail": f"{len(bad)} of {len(rows)} rows. First on line {line}: {first}"})
    return {"ok": not problems, "source": source, "rows": len(rows), "problems": problems}


def _similarity(a: str, b: str) -> float:
    """Name similarity that does not care about word order: tons_wet and wet_tons score high."""
    ta, tb = set(a.lower().split("_")), set(b.lower().split("_"))
    shared = sum(max(SequenceMatcher(None, x, y).ratio() for y in tb) for x in ta) / len(ta)
    return max(shared, SequenceMatcher(None, a.lower(), b.lower()).ratio())


def propose_mapping(source: str, path: Path) -> dict[str, str]:
    """Match each missing contract column to an unexpected incoming column, by name and by values.

    A candidate only counts if its values already satisfy the contract rule of
    the column it would become. That keeps a lookalike name with the wrong
    contents from being proposed.
    """
    columns = contract(source)["columns"]
    header, rows = _read(path, None)
    missing = [c for c in columns if c not in header]
    extra = [c for c in header if c not in columns]
    mapping: dict[str, str] = {}
    for want in missing:
        scored = []
        for have in extra:
            if have in mapping:
                continue
            values_fit = all(_value_problem(row[have], columns[want]) is None for row in rows[:200])
            if values_fit:
                scored.append((_similarity(want, have), have))
        if scored and max(scored)[0] >= 0.6:
            mapping[max(scored)[1]] = want
    # One column still missing, one still unexplained, and its values fit: match by elimination.
    # stopped_minutes for downtime_min shares no words, and this is how a person would pair them.
    left_missing = [c for c in missing if c not in mapping.values()]
    left_extra = [c for c in extra if c not in mapping]
    if len(left_missing) == 1 and len(left_extra) == 1:
        want, have = left_missing[0], left_extra[0]
        if all(_value_problem(row[have], columns[want]) is None for row in rows[:200]):
            mapping[have] = want
    return mapping


def propose_mapping_with_claude(source: str, path: Path, client, model: str) -> dict[str, str]:
    """Ask Claude for the mapping. The answer is filtered here and still has to pass check()."""
    columns = contract(source)["columns"]
    header, rows = _read(path, None)
    prompt = (
        "A source file no longer matches its data contract. Propose which incoming columns are renamed contract columns.\n"
        f"Contract columns: {json.dumps(columns, default=str)}\n"
        f"Incoming header: {header}\n"
        f"First rows: {json.dumps(rows[:5])}\n"
        'Reply with only a JSON object mapping incoming column name to contract column name. Use {} if nothing is a rename.'
    )
    reply = client.messages.create(model=model, max_tokens=300, messages=[{"role": "user", "content": prompt}])
    text = "".join(b.text for b in reply.content if b.type == "text")
    try:
        raw = json.loads(text[text.index("{"): text.rindex("}") + 1])
    except ValueError:
        return {}
    # The reply is untrusted input: keep only incoming columns that exist, mapped to contract columns that are missing.
    return {k: v for k, v in raw.items() if k in header and k not in columns and v in columns and v not in header}
