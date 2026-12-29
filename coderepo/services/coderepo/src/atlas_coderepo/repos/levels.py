from __future__ import annotations

from ..access import Level
from ..grants import RoleSet
from ..instances import HostKind

__all__ = ["level_of", "role_for"]

_ROLES = {
    HostKind.GITEA: {Level.READ: "read", Level.WRITE: "write", Level.OWNER: "admin"},
    HostKind.GITHUB: {Level.READ: "read", Level.WRITE: "write", Level.OWNER: "admin"},
    HostKind.GITLAB: {
        Level.READ: "reporter",
        Level.WRITE: "developer",
        Level.OWNER: "maintainer",
    },
}


def role_for(kind: HostKind, level: Level) -> str:
    return _ROLES[kind][level]


def level_of(kind: HostKind, role: str) -> Level:
    roles = RoleSet.of(kind)
    reached = [lv for lv, need in _ROLES[kind].items() if roles.rank(role) >= roles.rank(need)]
    return max(reached, default=Level.NONE)
