from __future__ import annotations

from collections.abc import Sequence
from typing import TYPE_CHECKING
from uuid import UUID

from atlas_ucclient import Grant, GrantInfo
from sqlalchemy.ext.asyncio import AsyncSession

from ..auth.agent_access import AgentAccess, can_see
from ..auth.catalog import AGENT_DATA
from ..auth.principal import LEVEL_RANK, Principal
from ..errors import Conflict, Forbidden, NotFound
from ..i18n import t
from ..repositories.agent import AgentRepository
from ..schemas.agent import AgentGrantCreate, AgentGrantPatch

if TYPE_CHECKING:
    from ..auth.uc import UCClient
    from ..db.models import Agent

__all__ = ["AgentSharing"]


class AgentSharing:
    def __init__(self, session: AsyncSession, uc: UCClient | None) -> None:
        self._repo = AgentRepository(session)
        self._access = AgentAccess(uc)
        self._uc = uc

    def _connected(self) -> UCClient:
        if self._uc is None:
            raise Conflict(t("agent.cantShare"))
        return self._uc

    async def _agent(self, agent_id: UUID) -> Agent:
        found = await self._repo.get(agent_id)
        if found is None:
            raise NotFound(t("agent.missing", agent_id=agent_id), agent_id=str(agent_id))
        return found[0]

    async def grants(self, agent_id: UUID) -> list[GrantInfo]:
        agent = await self._agent(agent_id)
        if self._uc is None:
            return []
        return await self._uc.data_acl(AGENT_DATA, str(agent.agent_uuid))

    async def grant(self, agent_id: UUID, body: AgentGrantCreate, *, operator: UUID) -> None:
        agent = await self._agent(agent_id)
        uc = self._connected()
        await uc.data_grant(
            AGENT_DATA,
            str(agent.agent_uuid),
            [
                Grant(body.level, s.type, s.id, body.include_sub and s.type == "dept")
                for s in body.subjects
            ],
            data_name=agent.name,
            operator_id=operator,
        )

    async def _own_acl(self, agent_id: UUID, acl_id: str) -> None:
        if acl_id not in {str(a["id"]) for a in await self.grants(agent_id)}:
            raise NotFound(t("agent.noGrant"))

    async def update(
        self, agent_id: UUID, acl_id: str, body: AgentGrantPatch, *, operator: UUID
    ) -> None:
        uc = self._connected()
        await self._own_acl(agent_id, acl_id)
        await uc.data_acl_update(acl_id, operator, level=body.level, include_sub=body.include_sub)

    async def revoke(self, agent_id: UUID, acl_id: str, *, operator: UUID) -> None:
        uc = self._connected()
        await self._own_acl(agent_id, acl_id)
        await uc.data_acl_delete(acl_id, operator)

    async def share_use(
        self,
        agent_ids: Sequence[UUID],
        user_ids: Sequence[UUID],
        *,
        principal: Principal,
    ) -> int:
        uc = self._connected()
        wanted = list(dict.fromkeys(agent_ids))
        found = await self._repo.get_many(wanted)
        levels = await self._access.levels(principal, [a for a, _ in found.values()])
        for agent_id in wanted:
            row = found.get(agent_id)
            if row is None or not can_see(row[0], levels[agent_id]):
                raise NotFound(t("agent.missing", agent_id=agent_id), agent_id=str(agent_id))
        acls = await uc.data_acls(AGENT_DATA, [str(i) for i in wanted])
        grants: dict[str, list[Grant]] = {}
        for agent_id in wanted:
            rows = acls[str(agent_id)]
            have = {str(r["subject"]["id"]) for r in rows if r["subject"]["type"] == "USER"}
            todo = [u for u in dict.fromkeys(map(str, user_ids)) if u not in have]
            if not todo:
                continue
            if LEVEL_RANK[levels[agent_id]] < LEVEL_RANK["OWNER"]:
                name = found[agent_id][0].name
                raise Forbidden(t("agent.ownerShares", name=name))
            grants[str(agent_id)] = [Grant.user("READ", u) for u in todo]
        await uc.data_grant_many(
            AGENT_DATA,
            grants,
            names={str(i): found[i][0].name for i in wanted},
            operator_id=principal.auth_uid,
        )
        return sum(len(rows) for rows in grants.values())
