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

SHARED_MANAGE = "settings:manage"


class OwnerAccess:
    def __init__(self, session: AsyncSession, agents: AgentAccess) -> None:
        self._session = session
        self._agents = agents

    async def require(
        self, principal: Principal, owner: CredentialOwner, *, manage: bool = True
    ) -> None:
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
