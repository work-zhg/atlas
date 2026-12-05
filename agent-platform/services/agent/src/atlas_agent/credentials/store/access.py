"""OwnerAccess（策略）：谁能管一个主体的凭据。

    人          只能管自己的（管理员也不能代管别人的私人凭据）
    数字员工    操作人是这个智能体的所有者（OWNER），且智能体以自己的身份运行
    共享        操作码 settings:manage（和「系统」菜单同一个判定）；只看不改人人都行（我的凭据页
                下方只读列出共享凭据）

★ 看不到的一律 404，不泄露存在；共享凭据看得到、改不了是 403。
★ 不经接口的内部调用（下发、清理）不经过它。
"""

from __future__ import annotations

from atlas_tenancy import TenantScope
from sqlalchemy.ext.asyncio import AsyncSession

from ...auth.agent_access import AgentAccess
from ...auth.principal import Principal
from ...db.models import Agent
from ...db.session import fetch_one
from ...errors import Forbidden
from .values import CredentialNotFound, CredentialOwner, OwnerKind

__all__ = ["SHARED_MANAGE", "OwnerAccess"]

#: 管共享凭据的操作码
SHARED_MANAGE = "settings:manage"


class OwnerAccess:
    def __init__(self, session: AsyncSession, agents: AgentAccess) -> None:
        self._session = session
        self._agents = agents

    async def require(
        self, principal: Principal, owner: CredentialOwner, *, manage: bool = True
    ) -> None:
        """manage=False：只看（共享凭据人人能看，其余和管理一样）。"""
        if owner.kind is OwnerKind.USER:
            if owner.uuid != principal.uid:
                raise CredentialNotFound("凭据不存在")
            return
        if owner.kind is OwnerKind.TENANT:
            if owner.uuid != TenantScope.require():
                raise CredentialNotFound("凭据不存在")
            if manage and not principal.has(SHARED_MANAGE):
                raise Forbidden("只有管理员能改共享凭据")
            return
        agent = await fetch_one(self._session, Agent, Agent.agent_uuid == owner.agent_uuid)
        if (
            agent is None
            or agent.digital_employee_uid != owner.uuid
            or not agent.acts_as_itself
            or agent.status == "archived"
        ):
            raise CredentialNotFound("凭据不存在")
        await self._agents.require(principal, agent, "OWNER")

    @staticmethod
    def can_manage_shared(principal: Principal) -> bool:
        return principal.has(SHARED_MANAGE)
