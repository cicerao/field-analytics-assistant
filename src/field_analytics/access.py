"""Access by role. Every query goes through here before it reaches the data."""
from dataclasses import dataclass

import yaml

from .config import ROLES_FILE


class AccessDenied(Exception):
    pass


@dataclass(frozen=True)
class Access:
    role: str
    sites: tuple[str, ...]
    regions: tuple[str, ...]
    can_request_actions: bool

    @classmethod
    def for_role(cls, role: str) -> "Access":
        roles = yaml.safe_load(ROLES_FILE.read_text())["roles"]
        if role not in roles:
            raise AccessDenied(f"unknown role: {role!r}")
        r = roles[role]
        return cls(role, tuple(r.get("sites", [])), tuple(r.get("regions", [])), bool(r.get("can_request_actions", False)))

    def allowed(self, scope: str, value: str | None) -> tuple[str, ...]:
        """Values of a scope ('site' or 'region') this query may read.

        Asking for a value outside the role is refused, not silently emptied.
        """
        granted = {"site": self.sites, "region": self.regions}[scope]
        if not granted:
            raise AccessDenied(f"role {self.role!r} cannot read data scoped by {scope}")
        if value is None:
            return granted
        if value not in granted:
            raise AccessDenied(f"role {self.role!r} cannot read {scope} {value!r}")
        return (value,)

    def sites_for(self, site: str | None) -> tuple[str, ...]:
        return self.allowed("site", site)
