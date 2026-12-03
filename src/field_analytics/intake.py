"""Take a file from a source: accept it, or quarantine it and ask a person.

    accepted                    the file meets the contract
    accepted_with_known_mapping a rename a person approved before makes it meet the contract
    pending_approval            quarantined, with a proposed repair waiting for a person
    needs_a_person              quarantined, and no rename explains the problem

Nothing in quarantine reaches a metric.
"""
import csv
import json
import shutil
import uuid
from datetime import datetime, timezone
from pathlib import Path

import yaml

from . import config, contracts


def _known_mappings(source: str) -> dict[str, str]:
    saved = yaml.safe_load(config.MAPPINGS_FILE.read_text()) or {}
    return {k: v for entry in (saved.get("mappings") or {}).get(source, []) for k, v in entry["rename"].items()}


def _accept(source: str, path: Path, mapping: dict[str, str]) -> Path:
    """Write the file under accepted/ with contract column names."""
    header, rows = contracts._read(path, mapping)
    dest = config.ACCEPTED_DIR / source / Path(path).name
    dest.parent.mkdir(parents=True, exist_ok=True)
    with dest.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=header)
        writer.writeheader()
        writer.writerows(rows)
    return dest


def load(source: str, path: Path, proposer=contracts.propose_mapping, proposed_by: str = "name and value matcher") -> dict:
    path = Path(path)
    report = contracts.check(source, path)
    if report["ok"]:
        return {"status": "accepted", "file": str(_accept(source, path, {})), "rows": report["rows"]}

    known = {k: v for k, v in _known_mappings(source).items()}
    if known and contracts.check(source, path, known)["ok"]:
        return {"status": "accepted_with_known_mapping", "file": str(_accept(source, path, known)), "rename": known, "rows": report["rows"]}

    quarantined = config.QUARANTINE_DIR / source / path.name
    quarantined.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy(path, quarantined)

    proposal = proposer(source, path)
    after = contracts.check(source, path, proposal) if proposal else report
    request = {
        "id": uuid.uuid4().hex[:8],
        "type": "schema_repair",
        "status": "pending_approval" if proposal and after["ok"] else "needs_a_person",
        "source": source,
        "source_owner": contracts.contract(source)["owner"],
        "file": str(quarantined),
        "problems": report["problems"],
        "proposed_rename": proposal,
        "proposed_by": proposed_by,
        "problems_left_after_rename": after["problems"],
        "requested_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    config.PENDING_DIR.mkdir(exist_ok=True)
    (config.PENDING_DIR / f"{request['id']}.json").write_text(json.dumps(request, indent=2))
    return request


def complete_repair(request: dict) -> dict:
    """Run after a person approves: apply the rename, check again, accept, and record the rename."""
    source, path, rename = request["source"], Path(request["file"]), request["proposed_rename"]
    report = contracts.check(source, path, rename)
    if not report["ok"]:
        return {**request, "status": "approved_but_still_failing", "problems_left_after_rename": report["problems"]}
    accepted = _accept(source, path, rename)
    saved = yaml.safe_load(config.MAPPINGS_FILE.read_text()) or {}
    saved.setdefault("mappings", {})
    saved["mappings"] = saved["mappings"] or {}
    saved["mappings"].setdefault(source, []).append({"rename": rename, "approved_on": datetime.now(timezone.utc).date().isoformat(), "request": request["id"]})
    header = config.MAPPINGS_FILE.read_text().split("mappings:")[0]
    config.MAPPINGS_FILE.write_text(header + yaml.safe_dump({"mappings": saved["mappings"]}, sort_keys=False))
    path.unlink()
    return {**request, "status": "approved_and_loaded", "accepted_file": str(accepted)}
