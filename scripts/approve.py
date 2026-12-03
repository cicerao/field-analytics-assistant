"""Approve or reject a pending request.  Usage: python scripts/approve.py <id> approve|reject

Approving a schema repair applies the rename, checks the contract again,
loads the file, and records the rename so the next file loads on its own.
"""
import json
import sys

from field_analytics import config, intake


def main() -> None:
    if len(sys.argv) != 3 or sys.argv[2] not in ("approve", "reject"):
        sys.exit(__doc__)
    path = config.PENDING_DIR / f"{sys.argv[1]}.json"
    if not path.exists():
        sys.exit(f"no pending request with id {sys.argv[1]}")
    request = json.loads(path.read_text())
    if sys.argv[2] == "reject":
        request["status"] = "rejected"
    elif request["type"] == "schema_repair":
        if request["status"] != "pending_approval":
            sys.exit(f"request {request['id']} has status {request['status']} and cannot be approved")
        request = intake.complete_repair(request)
    else:
        request["status"] = "approved"
    path.write_text(json.dumps(request, indent=2))
    print(f"{request['id']}: {request['status']}")


if __name__ == "__main__":
    main()
