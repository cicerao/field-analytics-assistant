"""Generate the synthetic dataset used by this sample.

Every number here is made up. The script is seeded, so running it again
produces the same file that is committed in data/machine_hours.csv.

One row is one machine for one clock hour: wet tons harvested, the moisture
of that material, and minutes the machine was stopped.
"""
import csv
import random
from datetime import datetime, timedelta
from pathlib import Path

SITES = {"north": ["H01", "H02", "H03", "H04"], "river": ["H05", "H06", "H07", "H08"], "ridge": ["H09", "H10", "H11", "H12"]}
START = datetime(2026, 9, 1, 6, 0)  # first day shift starts at 06:00
DAYS = 30


def main() -> None:
    rng = random.Random(42)
    out = Path(__file__).parent / "machine_hours.csv"
    with out.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["ts", "site", "machine_id", "tons_wet", "moisture_pct", "downtime_min"])
        for hour in range(DAYS * 24):
            ts = START + timedelta(hours=hour)
            night = not (6 <= ts.hour < 18)
            for site, machines in SITES.items():
                for m in machines:
                    # Night shift on the river site runs slower. The eval set
                    # asks about that gap, the way an operations manager would.
                    base = 14.0 - (3.5 if night and site == "river" else 1.0 if night else 0.0)
                    downtime = rng.choice([0, 0, 0, 0, 5, 10, 20, 45]) if rng.random() < 0.35 else 0
                    tons = max(0.0, rng.gauss(base, 1.8)) * (60 - downtime) / 60
                    moisture = rng.uniform(42, 55)
                    w.writerow([ts.isoformat(sep=" "), site, m, f"{tons:.2f}", f"{moisture:.1f}", downtime])
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
