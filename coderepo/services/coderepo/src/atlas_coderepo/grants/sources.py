from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from enum import StrEnum

from ..instances import CodeHost, HostMember, HostProject
from .roles import RoleSet

__all__ = ["MemberSource", "MemberView", "SourceResolver"]


class MemberSource(StrEnum):
    DIRECT = "direct"
    INHERITED = "inherited"
    SHARED = "shared"


@dataclass(frozen=True)
class MemberView:
    remote_user_id: str
    username: str
    role: str
    expires_on: date | None
    source: MemberSource
    source_path: str | None
    direct_role: str | None
    blocked: bool = False


class SourceResolver:
    @staticmethod
    async def resolve(host: CodeHost, project: HostProject, roles: RoleSet) -> list[MemberView]:
        ref = project.ref
        effective = await host.members(ref, effective=True)
        direct = {m.user_id: m for m in await host.members(ref, effective=False)}
        # 逐个：每个群组各取自己的成员，实例没有一次取几个群组的接口
        inherited = [
            (g.path, {m.user_id: m for m in await host.group_members(g.id)})
            for g in project.ancestors
        ]
        # 逐个：同上
        shared = [
            (
                s.path,
                s.max_role,
                {m.user_id: m for m in await host.group_members(s.group_id, effective=True)},
            )
            for s in project.shares
        ]
        views = [SourceResolver._label(m, direct, inherited, shared, roles) for m in effective]
        views.sort(key=lambda v: (-roles.rank(v.role), v.username))
        return views

    @staticmethod
    def _label(
        m: HostMember,
        direct: dict[str, HostMember],
        inherited: list[tuple[str, dict[str, HostMember]]],
        shared: list[tuple[str, str, dict[str, HostMember]]],
        roles: RoleSet,
    ) -> MemberView:
        cands: list[tuple[int, int, MemberSource, str | None]] = []
        d = direct.get(m.user_id)
        if d is not None:
            cands.append((roles.rank(d.role), 0, MemberSource.DIRECT, None))
        for path, members in reversed(inherited):
            g = members.get(m.user_id)
            if g is not None:
                cands.append((roles.rank(g.role), 1, MemberSource.INHERITED, path))
        for path, max_role, members in shared:
            s = members.get(m.user_id)
            if s is not None:
                capped = min(roles.rank(s.role or max_role), roles.rank(max_role))
                cands.append((capped, 2, MemberSource.SHARED, path))
        want = roles.rank(m.role)
        exact = sorted((c for c in cands if c[0] == want), key=lambda c: c[1])
        source, via = MemberSource.INHERITED, None
        if exact:
            _, _, source, via = exact[0]
        elif cands:
            _, _, source, via = max(cands, key=lambda c: (c[0], -c[1]))
        return MemberView(
            remote_user_id=m.user_id,
            username=m.username,
            role=m.role,
            expires_on=m.expires_on,
            source=source,
            source_path=via,
            direct_role=d.role if d is not None else None,
            blocked=m.blocked,
        )
