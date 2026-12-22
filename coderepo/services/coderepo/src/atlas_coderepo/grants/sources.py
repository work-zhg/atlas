"""SourceResolver：给有效成员标来源。

c4-model/coderepo/code-grants.html 的 MemberView、MemberSource。

有效角色用实例算好的（GitLab 的 /members/all），本系统不重算继承和共享的规则；只再取项目的直接成员、
上级群组的成员、共享群组的成员（每个群组一次调用，一个项目通常不超过 5 个），和有效成员对上：

    直接授权       项目的直接成员
    继承自 X       上级群组 X 的成员
    共享自群组 Y   项目共享给了 Y，Y 的成员按共享时给的最高角色封顶

一个人有好几个来源时，取给出他有效角色的那个（同级时直接 > 继承 > 共享）。
★ 只有直接授权能在这里改，继承和共享来的要到对应的群组上改。
"""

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
    """项目页上的一行。subject_uid 由入口按账号对应填（对不上为空）。"""

    remote_user_id: str
    username: str
    role: str
    expires_on: date | None
    source: MemberSource
    #: 继承、共享来的：哪个群组；None = 实例上别的设置给的（如 GitHub 组织的默认权限）
    source_path: str | None
    #: 他在这里的直接授权（有它才能在这里改、移除）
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
        # (角色的先后, 同级时的优先, 来源, 群组)
        cands: list[tuple[int, int, MemberSource, str | None]] = []
        d = direct.get(m.user_id)
        if d is not None:
            cands.append((roles.rank(d.role), 0, MemberSource.DIRECT, None))
        for path, members in reversed(inherited):  # 离项目近的群组先算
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
        if exact:
            _, _, source, path = exact[0]
        elif cands:
            _, _, source, path = max(cands, key=lambda c: (c[0], -c[1]))
        else:
            source, path = MemberSource.INHERITED, None
        return MemberView(
            remote_user_id=m.user_id,
            username=m.username,
            role=m.role,
            expires_on=m.expires_on,
            source=source,
            source_path=path,
            direct_role=d.role if d is not None else None,
            blocked=m.blocked,
        )
