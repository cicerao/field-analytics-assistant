"""A small usage log: what people ask for, and what gets refused.

The point is product signal. The metric and grouping people request most is
the next screen worth building, and a role that keeps getting refused is
either missing access it should have or asking for something nobody defined.

The log records the role, never the person, and never the rows returned.
Set FIELD_ANALYTICS_LOG=off to turn it off.
"""
import json
import os
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from . import config


def _path() -> Path:
    return Path(os.environ.get("FIELD_ANALYTICS_LOG_FILE", config.USAGE_LOG))


def record(kind: str, role: str, **fields) -> None:
    if os.environ.get("FIELD_ANALYTICS_LOG", "").lower() == "off":
        return
    event = {"at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "kind": kind, "role": role, **fields}
    path = _path()
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a") as f:
        f.write(json.dumps(event) + "\n")


def read() -> list[dict]:
    path = _path()
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()] if path.exists() else []


def summarize(events: list[dict]) -> dict:
    """Count what was asked for, grouped the way a product owner would read it."""
    queries = [e for e in events if e["kind"] == "query"]
    asked = Counter((e["metric"], " by " + ", ".join(e["group_by"]) if e.get("group_by") else "") for e in queries if e["ok"])
    refused = Counter((e["role"], e.get("error", "")) for e in queries if not e["ok"])
    questions = Counter(e["question"].strip().lower() for e in events if e["kind"] == "question")
    return {
        "queries": len(queries),
        "most_requested": [{"view": m + g, "count": n} for (m, g), n in asked.most_common(10)],
        "refusals": [{"role": r, "reason": why, "count": n} for (r, why), n in refused.most_common(10)],
        "repeated_questions": [{"question": q, "count": n} for q, n in questions.most_common(10) if n > 1],
    }
