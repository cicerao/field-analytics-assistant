import json
import shutil
from types import SimpleNamespace as NS

import pytest

from field_analytics import config, contracts, intake

SAMPLES = config.ROOT / "data" / "samples"
UPGRADE = SAMPLES / "machine_hours_after_upgrade.csv"
UNIT_CHANGE = SAMPLES / "machine_hours_unit_change.csv"
RENAME = {"wet_tons": "tons_wet", "moisture_percent": "moisture_pct", "stopped_minutes": "downtime_min"}


@pytest.fixture(autouse=True)
def sandbox(tmp_path, monkeypatch):
    """Quarantine, accepted files, pending requests, and approved renames all live in tmp for the test."""
    mappings = tmp_path / "source_mappings.yaml"
    shutil.copy(config.MAPPINGS_FILE, mappings)
    monkeypatch.setattr(config, "MAPPINGS_FILE", mappings)
    for name in ("QUARANTINE_DIR", "ACCEPTED_DIR", "PENDING_DIR"):
        monkeypatch.setattr(config, name, tmp_path / name.lower())


@pytest.mark.parametrize("source, file", [("machine_hours", config.DATA_FILE), ("dealer_sales", config.SALES_FILE)])
def test_the_published_data_meets_its_own_contract(source, file):
    report = contracts.check(source, file)
    assert report["ok"] and report["problems"] == [] and report["rows"] > 0


def test_renamed_columns_are_reported_as_missing_and_unexpected():
    kinds = {(p["kind"], p["column"]) for p in contracts.check("machine_hours", UPGRADE)["problems"]}
    assert ("missing_column", "tons_wet") in kinds and ("unexpected_column", "wet_tons") in kinds


def test_the_matcher_proposes_the_rename_and_the_proposal_passes_the_contract():
    assert contracts.propose_mapping("machine_hours", UPGRADE) == RENAME
    assert contracts.check("machine_hours", UPGRADE, RENAME)["ok"]


def test_a_broken_file_is_quarantined_with_a_proposal_and_nothing_is_accepted():
    request = intake.load("machine_hours", UPGRADE)
    assert request["status"] == "pending_approval" and request["proposed_rename"] == RENAME
    assert (config.QUARANTINE_DIR / "machine_hours" / UPGRADE.name).exists()
    assert not config.ACCEPTED_DIR.exists()


def test_after_approval_the_file_loads_and_the_next_one_loads_on_its_own():
    done = intake.complete_repair(intake.load("machine_hours", UPGRADE))
    assert done["status"] == "approved_and_loaded"
    accepted = (config.ACCEPTED_DIR / "machine_hours" / UPGRADE.name).read_text()
    assert accepted.splitlines()[0] == "ts,site,machine_id,tons_wet,moisture_pct,downtime_min"
    assert intake.load("machine_hours", UPGRADE)["status"] == "accepted_with_known_mapping"


def test_a_unit_change_cannot_be_repaired_by_a_rename():
    request = intake.load("machine_hours", UNIT_CHANGE)
    assert request["status"] == "needs_a_person" and request["proposed_rename"] == {}
    assert request["problems"][0]["kind"] == "bad_values" and request["problems"][0]["column"] == "moisture_pct"


def reply(text):
    client = NS()
    client.messages = NS(create=lambda **kw: NS(content=[NS(type="text", text=text)]))
    return client


def test_a_good_proposal_from_claude_is_used():
    client = reply("Here is the mapping: " + json.dumps(RENAME))
    assert contracts.propose_mapping_with_claude("machine_hours", UPGRADE, client, "any") == RENAME


def test_a_proposal_from_claude_is_filtered_before_it_is_trusted():
    # Invented columns, a contract column that is not missing, and a reply that is not JSON at all.
    client = reply(json.dumps({"wet_tons": "tons_wet", "no_such_column": "site", "ts": "machine_id", "stopped_minutes": "drop table"}))
    assert contracts.propose_mapping_with_claude("machine_hours", UPGRADE, client, "any") == {"wet_tons": "tons_wet"}
    assert contracts.propose_mapping_with_claude("machine_hours", UPGRADE, reply("I cannot help with that."), "any") == {}


def test_a_wrong_proposal_does_not_get_a_file_out_of_quarantine():
    swapped = lambda s, p: {"wet_tons": "moisture_pct", "moisture_percent": "tons_wet", "stopped_minutes": "downtime_min"}
    request = intake.load("machine_hours", UPGRADE, swapped, "a confused proposer")
    assert request["status"] == "needs_a_person" and request["problems_left_after_rename"]
