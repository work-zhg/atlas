from __future__ import annotations

from dataclasses import dataclass

from ..access import Level
from ..accounts import Account, LinkState
from ..errors import Forbidden, Invalid
from ..i18n import t
from ..instances import CodeHost, ProjectRef
from .roles import RoleSet

__all__ = ["ActorRef", "ManageDecision", "ManagePolicy"]


@dataclass(frozen=True)
class ActorRef:
    uid: str
    instance_level: Level


@dataclass(frozen=True)
class ManageDecision:
    can_view: bool
    can_manage: bool
    max_role: str | None
    my_role: str | None

    def require_manage(self, roles: RoleSet) -> None:
        if not self.can_manage:
            raise Forbidden(
                "PROJECT_MANAGE_FORBIDDEN",
                t("grant.needManage", name=roles.manage_role().name),
                my_role=self.my_role,
            )

    def require_grantable(self, roles: RoleSet, role: str) -> None:
        r = roles.get(role)
        if not r.grantable or roles.rank(role) < 0:
            raise Invalid("ROLE_NOT_GRANTABLE", t("grant.roleNotAllowed", role=role))
        if roles.rank(role) > roles.rank(self.max_role):
            raise Forbidden(
                "ROLE_TOO_HIGH",
                t("grant.roleTooHigh", name=roles.get(self.max_role or "").name),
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
        if actor.instance_level >= Level.WRITE:
            return ManageDecision(True, True, roles.top().key, None)
        my_role = None
        if account is not None and account.link_state is LinkState.LINKED:
            mine = await host.member(ref, account.remote_user_id, effective=True)
            my_role = mine.role if mine else None
        can_manage = my_role is not None and roles.can_manage(my_role)
        return ManageDecision(
            can_view=actor.instance_level >= Level.READ or my_role is not None,
            can_manage=can_manage,
            max_role=my_role if can_manage else None,
            my_role=my_role,
        )
