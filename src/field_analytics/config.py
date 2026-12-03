from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA_FILE = ROOT / "data" / "machine_hours.csv"
SALES_FILE = ROOT / "data" / "dealer_sales.csv"
METRICS_FILE = ROOT / "semantic" / "metrics.yaml"
ROLES_FILE = ROOT / "semantic" / "roles.yaml"
PENDING_DIR = ROOT / "pending_requests"
USAGE_LOG = ROOT / "logs" / "usage.jsonl"
