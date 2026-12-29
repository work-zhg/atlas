from __future__ import annotations

from dataclasses import dataclass

from ..i18n import t
from ..instances import HostKind

__all__ = ["Role", "RoleSet"]


@dataclass(frozen=True)
class Role:
    key: str
    name: str
    en: str
    hint: str = ""
    grantable: bool = True


@dataclass(frozen=True)
class RoleSet:
    kind: HostKind
    roles: tuple[Role, ...]
    manage: str

    @classmethod
    def of(cls, kind: HostKind) -> RoleSet:
        return _SETS[kind]

    def rank(self, key: str | None) -> int:
        for i, r in enumerate(self.roles):
            if r.key == key:
                return i
        return -1

    def get(self, key: str) -> Role:
        for r in self.roles:
            if r.key == key:
                return r
        return Role(key, key, key, grantable=False)

    def manage_role(self) -> Role:
        return self.get(self.manage)

    def can_manage(self, key: str | None) -> bool:
        return self.rank(key) >= self.rank(self.manage)

    def top(self) -> Role:
        return [r for r in self.roles if r.grantable][-1]

    def grantable(self, up_to: str | None = None) -> list[Role]:
        limit = self.rank(up_to) if up_to else len(self.roles)
        return [r for i, r in enumerate(self.roles) if r.grantable and i <= limit]


_SETS = {
    HostKind.GITLAB: RoleSet(
        HostKind.GITLAB,
        (
            Role(
                "minimal_access",
                t("role.minimalAccess"),
                "Minimal Access",
                t("role.minimalAccessHint"),
                grantable=False,
            ),
            Role("guest", t("role.guest"), "Guest", t("role.guestHint")),
            Role("planner", t("role.planner"), "Planner", t("role.plannerHint"), grantable=False),
            Role("reporter", t("role.reporter"), "Reporter", t("role.reporterHint")),
            Role("developer", t("role.developer"), "Developer", t("role.developerHint")),
            Role("maintainer", t("role.maintainer"), "Maintainer", t("role.maintainerHint")),
            Role("owner", t("role.owner"), "Owner", t("role.ownerHint")),
        ),
        manage="maintainer",
    ),
    HostKind.GITHUB: RoleSet(
        HostKind.GITHUB,
        (
            Role("read", t("role.read"), "Read", t("role.readIssuesHint")),
            Role("triage", t("role.triage"), "Triage", t("role.triageHint")),
            Role("write", t("role.write"), "Write", t("role.writeHint")),
            Role("maintain", t("role.maintain"), "Maintain", t("role.maintainHint")),
            Role("admin", t("role.manage"), "Admin", t("role.manageHint")),
        ),
        manage="admin",
    ),
    HostKind.GITEA: RoleSet(
        HostKind.GITEA,
        (
            Role("read", t("role.read"), "Read", t("role.readHint")),
            Role("write", t("role.write"), "Write", t("role.writeHint")),
            Role("admin", t("role.admin"), "Admin", t("role.adminHint")),
            Role("owner", t("role.owner"), "Owner", t("role.repoOwnerHint"), grantable=False),
        ),
        manage="admin",
    ),
}
