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
    can_request_actions: bool

    @classmethod
    def for_role(cls, role: str) -> "Access":
        roles = yaml.safe_load(ROLES_FILE.read_text())["roles"]
        if role not in roles:
            raise AccessDenied(f"unknown role: {role!r}")
        r = roles[role]
        return cls(role, tuple(r["sites"]), bool(r.get("can_request_actions", False)))

    def sites_for(self, site: str | None) -> tuple[str, ...]:
        """Sites this query may read. Asking for a site outside the role is refused, not silently emptied."""
        if site is None:
            return self.sites
        if site not in self.sites:
            raise AccessDenied(f"role {self.role!r} cannot read site {site!r}")
        return (site,)
