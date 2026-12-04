from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
DATA_FILE = ROOT / "data" / "machine_hours.csv"
SALES_FILE = ROOT / "data" / "dealer_sales.csv"
METRICS_FILE = ROOT / "semantic" / "metrics.yaml"
ROLES_FILE = ROOT / "semantic" / "roles.yaml"
PENDING_DIR = ROOT / "pending_requests"
USAGE_LOG = ROOT / "logs" / "usage.jsonl"
CONTRACTS_FILE = ROOT / "semantic" / "contracts.yaml"
MAPPINGS_FILE = ROOT / "semantic" / "source_mappings.yaml"
QUARANTINE_DIR = ROOT / "quarantine"
ACCEPTED_DIR = ROOT / "accepted"
DEERE_DIR = ROOT / "data" / "deere"
FLEET_HOURS_FILE = ROOT / "data" / "fleet_engine_hours.csv"
FLEET_ALERTS_FILE = ROOT / "data" / "fleet_alerts.csv"


def fleet_timezone() -> str:
    """The time zone the operation runs in. Written with the fleet rules, read by the code."""
    return yaml.safe_load(METRICS_FILE.read_text())["subjects"]["fleet_hours"]["timezone"]
