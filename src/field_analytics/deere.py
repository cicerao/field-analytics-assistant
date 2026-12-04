"""Read John Deere Operations Center machine data and turn it into the two fleet tables.

Three resources are used, in the shapes published at developer.deere.com:
equipment, hours of operation, and alerts. A source is anything with those
three methods. FixtureSource reads the synthetic responses in data/deere.
ApiSource calls the API with an OAuth 2 access token.

The API answers in UTC and knows nothing about shifts. The business reads
machine time by production day and shift, in local time. So an engine
interval is converted to local time and cut at 06:00 and 18:00 before it is
written, and every piece lands whole in one production day and one shift.
"""
import csv
import json
from datetime import datetime, time, timedelta, timezone
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

from . import config, contracts

PLATFORM = "https://sandboxapi.deere.com/platform"
EQUIPMENT = "https://equipmentapi.deere.com/isg"
AXIOM = "application/vnd.deere.axiom.v3+json"
ALERT_WINDOW = timedelta(days=7)  # the alerts resource refuses a longer request
SHIFT_STARTS = (time(6), time(18))


class FixtureSource:
    """The synthetic responses committed in data/deere/responses."""

    def __init__(self, folder: Path = config.DEERE_DIR / "responses"):
        self.folder = Path(folder)

    def _values(self, name: str) -> list[dict]:
        return _as_list(json.loads((self.folder / name).read_text())["values"])

    def equipment(self) -> list[dict]:
        return self._values("equipment.json")

    def hours_of_operation(self, principal_id: int, start: datetime, end: datetime) -> list[dict]:
        return self._values(f"hoursOfOperation_{principal_id}.json")

    def alerts(self, principal_id: int, start: datetime, end: datetime) -> list[dict]:
        return self._values(f"alerts_{principal_id}.json")


class ApiSource:
    """The Operations Center API. The token comes from the OAuth 2 authorization code flow, scope eq1."""

    def __init__(self, token: str, organization_id: str, platform: str = PLATFORM, equipment: str = EQUIPMENT, fetch=None):
        self.token, self.organization_id = token, organization_id
        self.platform, self.equipment_base = platform, equipment
        self._fetch = fetch or _http_get

    def _pages(self, url: str, accept: str) -> list[dict]:
        values: list[dict] = []
        while url:
            body = self._fetch(url, {"Authorization": f"Bearer {self.token}", "Accept": accept})
            values += _as_list(body.get("values", []))
            url = next((link["uri"] for link in body.get("links", []) if link.get("rel") == "nextPage"), None)
        return values

    def equipment(self) -> list[dict]:
        query = urlencode({"organizationIds": self.organization_id, "categories": "Machine"})
        return self._pages(f"{self.equipment_base}/equipment?{query}", "application/json")

    def hours_of_operation(self, principal_id: int, start: datetime, end: datetime) -> list[dict]:
        query = urlencode({"startDate": _utc(start), "endDate": _utc(end)})
        return self._pages(f"{self.platform}/machines/{principal_id}/hoursOfOperation?{query}", AXIOM)

    def alerts(self, principal_id: int, start: datetime, end: datetime) -> list[dict]:
        values: list[dict] = []
        while start < end:
            stop = min(start + ALERT_WINDOW, end)
            query = urlencode({"startDate": _utc(start), "endDate": _utc(stop)})
            values += self._pages(f"{self.platform}/machines/{principal_id}/alerts?{query}", AXIOM)
            start = stop
        return values


def _http_get(url: str, headers: dict) -> dict:
    with urlopen(Request(url, headers=headers), timeout=30) as response:
        return json.load(response)


def _as_list(values) -> list[dict]:
    return [values] if isinstance(values, dict) else list(values)


def _utc(ts: datetime) -> str:
    return ts.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def to_local(stamp: str, zone: ZoneInfo) -> datetime:
    """An API timestamp (UTC, with or without milliseconds) as local wall clock time."""
    return datetime.fromisoformat(stamp.replace("Z", "+00:00")).astimezone(zone).replace(tzinfo=None)


def split_at_shift_changes(start: datetime, end: datetime) -> list[tuple[datetime, datetime]]:
    """Cut a local interval at every 06:00 and 18:00 it crosses."""
    pieces = []
    while start < end:
        candidates = [datetime.combine(start.date() + timedelta(days=d), t) for d in (0, 1) for t in SHIFT_STARTS]
        cut = min(min(c for c in candidates if c > start), end)
        pieces.append((start, cut))
        start = cut
    return pieces


def machine_sites(path: Path = config.DEERE_DIR / "machine_sites.csv") -> dict[int, dict]:
    """Which site each machine works at. The API does not know this. Operations owns the list."""
    with Path(path).open() as f:
        return {int(row["principal_id"]): row for row in csv.DictReader(f)}


def build_fleet_tables(source, start: datetime, end: datetime, out_dir: Path = config.ROOT / "data") -> dict:
    """Pull the three resources and write fleet_engine_hours.csv and fleet_alerts.csv.

    A machine the API returns that has no site is reported and left out, so a
    new machine never shows up under the wrong supervisor. Both files are
    checked against their data contract before this returns.
    """
    zone = ZoneInfo(config.fleet_timezone())
    sites = machine_sites()
    hours_rows, alert_rows, unassigned = [], [], []
    for machine in source.equipment():
        pid = int(machine["principalId"])
        if pid not in sites:
            unassigned.append(pid)
            continue
        who = [sites[pid]["site"], sites[pid]["machine_id"], pid]
        for interval in source.hours_of_operation(pid, start, end):
            for a, b in split_at_shift_changes(to_local(interval["startDate"], zone), to_local(interval["endDate"], zone)):
                hours_rows.append([a.isoformat(sep=" "), b.isoformat(sep=" "), *who, int(interval["engineState"])])
        for alert in source.alerts(pid, start, end):
            d = alert.get("definition", {})
            alert_rows.append([
                alert["id"], to_local(alert["time"], zone).isoformat(sep=" "), *who, alert["severity"], alert["color"],
                f"{d.get('threeLetterAcronym', '')} {d.get('suspectParameterName', '')}.{d.get('failureModeIndicator', '')}".strip(),
                d.get("description", ""), int(alert.get("occurrences", 1)),
            ])
    out_dir = Path(out_dir)
    tables = {
        "fleet_engine_hours": (["start_ts", "end_ts", "site", "machine_id", "principal_id", "engine_state"], hours_rows),
        "fleet_alerts": (["alert_id", "ts", "site", "machine_id", "principal_id", "severity", "color", "code", "description", "occurrences"], alert_rows),
    }
    report = {"unassigned_machines": unassigned}
    for name, (header, rows) in tables.items():
        path = out_dir / f"{name}.csv"
        with path.open("w", newline="") as f:
            csv.writer(f).writerows([header, *sorted(rows, key=lambda r: (r[1 if name == "fleet_alerts" else 0], r[3]))])
        result = contracts.check(name, path)
        if not result["ok"]:
            raise ValueError(f"{name} breaks its contract: {result['problems']}")
        report[name] = len(rows)
    return report
