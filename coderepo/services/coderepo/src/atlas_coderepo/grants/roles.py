from __future__ import annotations

from dataclasses import dataclass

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
                "minimal_access", "最小访问", "Minimal Access", "只能看到项目存在", grantable=False
            ),
            Role("guest", "访客", "Guest", "只能看议题、Wiki"),
            Role("planner", "规划者", "Planner", "能管议题和规划", grantable=False),
            Role("reporter", "报告者", "Reporter", "能拉代码、看合并请求"),
            Role("developer", "开发者", "Developer", "能推分支、提合并请求"),
            Role("maintainer", "维护者", "Maintainer", "能管理成员、保护分支"),
            Role("owner", "所有者", "Owner", "能删除、转移"),
        ),
        manage="maintainer",
    ),
    HostKind.GITHUB: RoleSet(
        HostKind.GITHUB,
        (
            Role("read", "读取", "Read", "能拉代码、提议题"),
            Role("triage", "分类", "Triage", "能管理议题和 PR"),
            Role("write", "写入", "Write", "能推代码"),
            Role("maintain", "维护", "Maintain", "能改仓库设置（不含危险操作）"),
            Role("admin", "管理", "Admin", "完全控制，能管理成员"),
        ),
        manage="admin",
    ),
    HostKind.GITEA: RoleSet(
        HostKind.GITEA,
        (
            Role("read", "读取", "Read", "能拉代码"),
            Role("write", "写入", "Write", "能推代码"),
            Role("admin", "管理员", "Admin", "能管理仓库和成员"),
            Role("owner", "所有者", "Owner", "仓库的主人", grantable=False),
        ),
        manage="admin",
    ),
}
