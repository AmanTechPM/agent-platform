"""People, teams and what each role may delegate to an agent (``config/directory.yaml``)."""

from __future__ import annotations

from dataclasses import dataclass, field
from fnmatch import fnmatchcase
from pathlib import Path

from agentplatform.core.config import load_yaml


@dataclass(frozen=True)
class User:
    id: str
    name: str
    team: str
    roles: tuple[str, ...]
    clearance: str


@dataclass
class Directory:
    users: dict[str, User]
    teams: dict[str, str]
    role_grants: dict[str, tuple[str, ...]] = field(default_factory=dict)

    @classmethod
    def load(cls, path: str | Path = "directory.yaml") -> Directory:
        raw = load_yaml(path)
        users = {
            uid: User(uid, u["name"], u["team"], tuple(u["roles"]), u["clearance"]) for uid, u in raw["users"].items()
        }
        grants = {role: tuple(spec.get("grants", [])) for role, spec in raw["roles"].items()}
        for u in users.values():
            unknown = set(u.roles) - set(grants)
            if unknown:
                raise ValueError(f"{u.id}: unknown roles {sorted(unknown)}")
            if u.team not in raw["teams"]:
                raise ValueError(f"{u.id}: unknown team {u.team}")
        return cls(users, dict(raw["teams"]), grants)

    def get(self, user_id: str) -> User | None:
        return self.users.get(user_id)

    def grants(self, user_id: str) -> tuple[str, ...]:
        user = self.users.get(user_id)
        if user is None:
            return ()
        return tuple(g for role in user.roles for g in self.role_grants.get(role, ()))

    def may_delegate(self, user_id: str, scope: str) -> bool:
        return any(fnmatchcase(scope, pattern) for pattern in self.grants(user_id))

    def has_role(self, user_id: str, role: str) -> bool:
        user = self.users.get(user_id)
        return bool(user and role in user.roles)

    def members(self, team: str) -> list[str]:
        return [u.id for u in self.users.values() if u.team == team]
