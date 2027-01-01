from __future__ import annotations

import logging
from typing import TYPE_CHECKING
from uuid import UUID

from atlas_ucclient import Grant

from ..auth.catalog import AGENT_DATA
from ..db.models import Agent
from ..errors import Conflict
from ..i18n import t
from ..providers.mcp.gateway import delete_agent_key, register_agent_key, rename_agent_key
from .model_access import ModelManagement

if TYPE_CHECKING:
    from ..auth.uc import UCClient
    from ..settings import Settings

__all__ = ["AgentRegistrar"]

log = logging.getLogger("atlas_agent.auth")


class AgentRegistrar:
    def __init__(self, uc: UCClient | None, settings: Settings | None = None) -> None:
        self.uc = uc
        self._settings = settings

    @staticmethod
    def employee_name(agent_name: str) -> str:
        return f"🤖 {agent_name}"

    def require(self) -> UCClient:
        if self.uc is None:
            raise Conflict(t("agent.noUserCenter"))
        return self.uc

    async def on_created(self, agent: Agent, owner: UUID) -> None:
        employee = await self.ensure_digital_employee(agent, owner=owner)
        await self._register(agent, owner=owner)
        if self._settings is not None:
            await ModelManagement(self._settings).register_agent(agent.agent_uuid, agent.name)
            if employee is not None:
                await register_agent_key(
                    self._settings, agent.agent_uuid, agent.name, holder=employee
                )

    async def ensure_digital_employee(self, agent: Agent, owner: UUID) -> UUID | None:
        if agent.digital_employee_uid is not None or self.uc is None:
            return agent.digital_employee_uid
        de = await self.uc.create_digital_employee(
            external_ref=str(agent.agent_uuid),
            name=self.employee_name(agent.name),
            owner_id=owner,
            description=(agent.description or "")[:200] or None,
        )
        agent.digital_employee_uid = UUID(str(de["id"]))
        log.info("agent=%s 数字员工=%s（%s）", agent.agent_uuid, de["id"], de.get("account"))
        return agent.digital_employee_uid

    async def _register(self, agent: Agent, owner: UUID) -> None:
        if self.uc is None:
            return
        await self.uc.data_grant(
            AGENT_DATA,
            str(agent.agent_uuid),
            [Grant.user("OWNER", str(owner))],
            data_name=agent.name,
        )

    async def on_renamed(self, agent: Agent) -> None:
        if self._settings is not None:
            await ModelManagement(self._settings).rename_agent(agent.agent_uuid, agent.name)
            await rename_agent_key(self._settings, agent.agent_uuid, agent.name)
        if self.uc is None:
            return
        await self.uc.data_rename(AGENT_DATA, str(agent.agent_uuid), agent.name)
        if agent.digital_employee_uid is not None:
            await self.uc.update_digital_employee(
                agent.digital_employee_uid, name=self.employee_name(agent.name)
            )

    async def on_status_changed(self, agent: Agent, *, before: str) -> None:
        if agent.status == "archived" and before != "archived" and self._settings is not None:
            await delete_agent_key(self._settings, agent.agent_uuid)
        if self.uc is None or agent.digital_employee_uid is None or before == agent.status:
            return
        if agent.status == "archived":
            await self.uc.set_digital_employee_enabled(agent.digital_employee_uid, False)
        elif before == "archived":
            await self.uc.set_digital_employee_enabled(agent.digital_employee_uid, True)
