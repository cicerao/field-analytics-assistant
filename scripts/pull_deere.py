"""Build the fleet tables from John Deere Operations Center machine data.

  python scripts/pull_deere.py           reads the synthetic responses in data/deere
  python scripts/pull_deere.py --live    calls the API (needs DEERE_ACCESS_TOKEN and DEERE_ORG_ID)
"""
import argparse
import json
import os
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from field_analytics import config, deere  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--start", default="2026-09-01T06:00")
    parser.add_argument("--end", default="2026-10-01T06:00")
    args = parser.parse_args()
    zone = ZoneInfo(config.fleet_timezone())
    start, end = (datetime.fromisoformat(v).replace(tzinfo=zone) for v in (args.start, args.end))
    if args.live:
        source = deere.ApiSource(os.environ["DEERE_ACCESS_TOKEN"], os.environ["DEERE_ORG_ID"])
    else:
        source = deere.FixtureSource()
    print(json.dumps(deere.build_fleet_tables(source, start, end), indent=2))


if __name__ == "__main__":
    main()
