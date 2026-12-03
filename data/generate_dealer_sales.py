"""Generate the synthetic dealer sales file. Every number is made up, and the script is seeded.

One row is one dealer, one product line, one day: units invoiced, list price, and the discount on those invoices.
"""
import csv
import random
from datetime import date, timedelta
from pathlib import Path

REGIONS = {"midwest": ["D01", "D02", "D03"], "south": ["D04", "D05", "D06"], "west": ["D07", "D08", "D09"]}
LINES = {"harvester": (412_000, 0.25), "forwarder": (298_000, 0.35), "parts": (1_850, 14.0)}  # list price, mean units a day
START, DAYS = date(2026, 9, 1), 30


def main() -> None:
    rng = random.Random(7)
    out = Path(__file__).parent / "dealer_sales.csv"
    with out.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["sale_date", "region", "dealer_id", "product_line", "units", "list_price", "discount_pct"])
        for d in range(DAYS):
            day = START + timedelta(days=d)
            for region, dealers in REGIONS.items():
                for dealer in dealers:
                    for line, (price, mean_units) in LINES.items():
                        units = sum(rng.random() < mean_units / 20 for _ in range(20)) if mean_units < 1 else max(0, round(rng.gauss(mean_units, 4)))
                        if units == 0:
                            continue
                        # The south discounts machines harder. The eval set asks about it.
                        base = 9.0 if region == "south" and line != "parts" else 4.0
                        discount = max(0.0, rng.gauss(base, 1.5))
                        w.writerow([day.isoformat(), region, dealer, line, units, price, f"{discount:.1f}"])
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
