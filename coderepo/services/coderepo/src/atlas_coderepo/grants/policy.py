"""ManagePolicy：能否管这个项目的成员、最多能授到哪一级（c4-model/coderepo/code-grants.html）。

    实例读写的人      不限（实例管理员）
    其他人            向实例取他在这个项目上的有效角色（一次调用）：到了「能管成员」那一级就能管，
                     授出的不高于自己 —— 和在实例上本来能做的一致，不多给也不收紧
    能不能看          实例只读以上；或者在这个项目上有任何有效角色

★ 管理权在本领域判（要用账号和项目角色），实例级别由入口算好传进来（ActorRef）。
"""

from __future__ import annotations

from dataclasses import dataclass

from ..access import InstanceLevel
from ..accounts import Account, LinkState
from ..errors import Forbidden, Invalid
from ..instances import CodeHost, ProjectRef
from .roles import RoleSet

__all__ = ["ActorRef", "ManageDecision", "ManagePolicy"]


@dataclass(frozen=True)
class ActorRef:
    """入口传进来的操作人：uid 和他对这个实例的级别（由身份与权限算好）。"""

    uid: str
    instance_level: InstanceLevel


@dataclass(frozen=True)
class ManageDecision:
    can_view: bool
    can_manage: bool
    #: 最多能授到哪一级（不能管时为空）
    max_role: str | None
    #: 他自己在这个项目上的有效角色（实例读写的人不去查，为空）
    my_role: str | None

    def require_manage(self, roles: RoleSet) -> None:
        if not self.can_manage:
            raise Forbidden(
                "PROJECT_MANAGE_FORBIDDEN",
                f"管理这个项目的成员要实例读写权限，或者在项目上是{roles.manage_role().name}以上",
                my_role=self.my_role,
            )

    def require_grantable(self, roles: RoleSet, role: str) -> None:
        r = roles.get(role)
        if not r.grantable or roles.rank(role) < 0:
            raise Invalid("ROLE_NOT_GRANTABLE", f"不能授这个角色：{role}")
        if roles.rank(role) > roles.rank(self.max_role):
            raise Forbidden(
                "ROLE_TOO_HIGH",
                f"授出的角色不能高于你自己（你最多能授{roles.get(self.max_role or '').name}）",
                max_role=self.max_role,
            )


class ManagePolicy:
    @staticmethod
    async def decide(
        actor: ActorRef,
        host: CodeHost,
        ref: ProjectRef,
        account: Account | None,
        roles: RoleSet,
    ) -> ManageDecision:
        if actor.instance_level >= InstanceLevel.WRITE:
            return ManageDecision(True, True, roles.top().key, None)
        my_role = None
        if account is not None and account.link_state is LinkState.LINKED:
            mine = await host.member(ref, account.remote_user_id, effective=True)
            my_role = mine.role if mine else None
        can_manage = my_role is not None and roles.can_manage(my_role)
        return ManageDecision(
            can_view=actor.instance_level >= InstanceLevel.READ or my_role is not None,
            can_manage=can_manage,
            max_role=my_role if can_manage else None,
            my_role=my_role,
        )
