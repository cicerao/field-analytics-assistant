"""Approve or reject a pending request.  Usage: python scripts/approve.py <id> approve|reject"""
import json
import sys
from pathlib import Path

PENDING = Path(__file__).resolve().parents[1] / "pending_requests"


def main() -> None:
    if len(sys.argv) != 3 or sys.argv[2] not in ("approve", "reject"):
        sys.exit(__doc__)
    path = PENDING / f"{sys.argv[1]}.json"
    if not path.exists():
        sys.exit(f"no pending request with id {sys.argv[1]}")
    request = json.loads(path.read_text())
    request["status"] = "approved" if sys.argv[2] == "approve" else "rejected"
    path.write_text(json.dumps(request, indent=2))
    print(f"{request['id']}: {request['status']}")


if __name__ == "__main__":
    main()
