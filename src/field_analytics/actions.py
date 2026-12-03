"""Actions the assistant may propose. Nothing here executes on its own.

A request is written to pending_requests/ and waits for a person to approve
it with scripts/approve.py. The model can ask. A person decides.
"""
import json
import uuid
from datetime import date, datetime, timezone

from .access import Access, AccessDenied
from .config import PENDING_DIR


def request_maintenance_window(access: Access, site: str, machine_id: str, day: str, shift: str, reason: str) -> dict:
    if not access.can_request_actions:
        raise AccessDenied(f"role {access.role!r} cannot request actions")
    access.sites_for(site)
    if shift not in ("day", "night"):
        raise ValueError("shift must be 'day' or 'night'")
    date.fromisoformat(day)
    request = {
        "id": uuid.uuid4().hex[:8],
        "type": "maintenance_window",
        "status": "pending_approval",
        "requested_by_role": access.role,
        "requested_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "site": site,
        "machine_id": machine_id,
        "day": day,
        "shift": shift,
        "reason": reason[:500],
    }
    PENDING_DIR.mkdir(exist_ok=True)
    (PENDING_DIR / f"{request['id']}.json").write_text(json.dumps(request, indent=2))
    return request
