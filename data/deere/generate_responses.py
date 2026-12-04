"""Generate synthetic John Deere Operations Center API responses.

Every value here is made up. No customer organization was read to build it.
The files follow the response shapes published at developer.deere.com for
three resources: equipment, hours of operation, and alerts. Timestamps are
UTC, the way the API returns them.

The script is seeded, so running it again writes the same files.
"""
import json
import random
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

OUT = Path(__file__).parent / "responses"
LOCAL = ZoneInfo("America/Chicago")
START = datetime(2026, 9, 1, 6, 0, tzinfo=LOCAL)  # first day shift
DAYS = 30
PLATFORM = "https://sandboxapi.deere.com/platform"
SITES = {"north": ["H01", "H02", "H03", "H04"], "river": ["H05", "H06", "H07", "H08"], "ridge": ["H09", "H10", "H11", "H12"]}
MACHINES = [(900100 + i, name, site) for i, (site, name) in enumerate((s, m) for s, ms in SITES.items() for m in ms)]

# Synthetic alert definitions. The codes and texts are invented for this sample.
DEFINITIONS = [
    ("100001", "3", "ECU", "Synthetic: engine coolant temperature above normal."),
    ("100002", "1", "HYD", "Synthetic: hydraulic oil level low."),
    ("100003", "16", "TCU", "Synthetic: transmission oil temperature high."),
    ("100004", "31", "CAB", "Synthetic: cab door open while moving."),
    ("100005", "9", "JDL", "Synthetic: telematics gateway lost a message."),
    ("100006", "2", "CRN", "Synthetic: crane sensor signal erratic."),
]
SEVERITY = [("INFO", "BLUE", 0.6), ("MEDIUM", "YELLOW", 0.3), ("HIGH", "RED", 0.1)]


def utc(ts: datetime, millis: bool = False) -> str:
    return ts.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z" if millis else "%Y-%m-%dT%H:%M:%SZ")


def machine_link(pid: int) -> list[dict]:
    return [{"rel": "machine", "uri": f"{PLATFORM}/machines/{pid}"}]


def hours_of_operation(rng: random.Random, pid: int, site: str) -> dict:
    end, t, on, values = START + timedelta(days=DAYS), START, True, []
    while t < end:
        night = not (6 <= t.hour < 18)
        if on:
            minutes = max(20, int(rng.gauss(210, 60)))
        else:
            # The river site stops longer at night. The production data tells the same story.
            minutes = max(5, int(rng.gauss(75 if night and site == "river" else 25, 10)))
        stop = min(t + timedelta(minutes=minutes), end)
        values.append({"links": machine_link(pid), "startDate": utc(t), "endDate": utc(stop), "engineState": 1 if on else 0})
        t, on = stop, not on
        if rng.random() < 0.03:
            # The terminal was powered off. The API records nothing for this stretch.
            t = min(t + timedelta(minutes=rng.randint(60, 240)), end)
    return {"links": [{"rel": "self", "uri": f"{PLATFORM}/machines/{pid}/hoursOfOperation"}], "total": len(values), "values": values}


def alerts(rng: random.Random, pid: int, name: str, counter: list[int]) -> dict:
    values = []
    for day in range(DAYS):
        expected = 1.2 if name == "H07" else 0.4  # one machine that needs attention
        for _ in range(sum(rng.random() < expected / 3 for _ in range(3))):
            when = START + timedelta(days=day, minutes=rng.randint(0, 24 * 60 - 1))
            spn, fmi, acronym, text = rng.choice(DEFINITIONS)
            severity, color, _ = rng.choices(SEVERITY, weights=[w for *_, w in SEVERITY])[0]
            counter[0] += 1
            values.append({
                "@type": "DiagnosticTroubleCodeAlert",
                "duration": {"@type": "measurementAsInteger", "valueAsInteger": str(rng.randint(1, 600)), "unit": "Seconds"},
                "occurrences": str(rng.randint(1, 4)),
                "definition": {
                    "@type": "DiagnosticTroubleCodeAlertDefinition",
                    "suspectParameterName": spn, "failureModeIndicator": fmi,
                    "threeLetterAcronym": acronym, "description": text,
                },
                "id": str(counter[0]),
                "time": utc(when, millis=True),
                "color": color, "severity": severity,
                "acknowledgementStatus": "N", "ignored": False, "invisible": False,
                "links": [{"@type": "Link", **machine_link(pid)[0]}],
            })
    values.sort(key=lambda v: v["time"])
    return {"links": [{"rel": "self", "uri": f"{PLATFORM}/machines/{pid}/alerts"}], "total": len(values), "values": values}


def main() -> None:
    rng = random.Random(7)
    OUT.mkdir(exist_ok=True)
    equipment = {"links": [], "values": [
        {"name": name, "serialNumber": f"SYNTHETIC{pid}", "make": {"name": "JOHN DEERE"}, "type": {"name": "Harvester"},
         "model": {"name": "Synthetic H"}, "organization": [{"@type": "Resource", "id": 1234}],
         "telematicsCapable": True, "archived": False, "principalId": pid}
        for pid, name, _ in MACHINES]}
    (OUT / "equipment.json").write_text(json.dumps(equipment, indent=1))
    counter = [5000]
    for pid, name, site in MACHINES:
        (OUT / f"hoursOfOperation_{pid}.json").write_text(json.dumps(hours_of_operation(rng, pid, site)))
        (OUT / f"alerts_{pid}.json").write_text(json.dumps(alerts(rng, pid, name, counter)))
    with (OUT.parent / "machine_sites.csv").open("w") as f:
        f.write("principal_id,machine_id,site\n")
        f.writelines(f"{pid},{name},{site}\n" for pid, name, site in MACHINES)
    print(f"wrote {OUT}")


if __name__ == "__main__":
    main()
