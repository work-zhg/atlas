"""IdentityView：「身份」页签（c4-model/agent/agents/code-agents-identity.html）。"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any
from uuid import UUID

from ..auth.uc import UCError
from ..db.models import Agent, AgentVersion
from ..providers.knowledge import KnowledgeService, KnowledgeUnavailable
from ..schemas.agent import AgentIdentityOut, AgentSpecIn, DigitalEmployeeOut, KnowledgeAccessOut

if TYPE_CHECKING:
    from ..auth.uc import UCClient
    from ..settings import Settings

__all__ = ["IdentityView"]


class IdentityView:
    def __init__(self, uc: UCClient | None, settings: Settings | None) -> None:
        self._uc = uc
        self._settings = settings

    async def of(self, agent: Agent, version: AgentVersion) -> AgentIdentityOut:
        """「身份」页签：数字员工、权限类型；以 Agent 为权限时列出所选知识集数字员工能不能用。"""
        out = AgentIdentityOut(auth_subject=agent.auth_subject)  # type: ignore[arg-type]
        if agent.digital_employee_uid is not None:
            de: dict[str, Any] = {"id": agent.digital_employee_uid}
            if self._uc is not None:
                try:
                    info = await self._uc.digital_employee(agent.digital_employee_uid)
                    de |= {k: info.get(k) for k in ("account", "name", "status", "owner_id")}
                except UCError as exc:
                    if exc.status_code != 404:
                        raise
                    out.notices.append("用户中心里找不到这个数字员工（可能被删除），请联系管理员")
            out.digital_employee = DigitalEmployeeOut(**de)
        elif agent.acts_as_itself:
            out.notices.append("还没有数字员工：依赖授权的工具都不可用，请联系管理员回填")
        set_ids = AgentSpecIn.model_validate(version.spec).knowledge.selected_set_ids()
        out.knowledge = [KnowledgeAccessOut(id=d) for d in set_ids]
        if agent.acts_as_itself and agent.digital_employee_uid is not None and set_ids:
            try:
                readable = await self._readable(agent.digital_employee_uid, set_ids)
            except KnowledgeUnavailable:
                readable = None
            if readable is not None:
                names = {d["id"]: d.get("name") for d in readable}
                out.knowledge = [
                    KnowledgeAccessOut(id=d, name=names.get(d), readable=d in names)
                    for d in set_ids
                ]
                if any(k.readable is False for k in out.knowledge):
                    out.notices.append(
                        "数字员工用不了部分知识集（里面没有它能读的库，或已删除）："
                        "运行时这些知识集不可用，请库的所有者共享给它"
                    )
        return out

    async def _readable(self, auth_uid: UUID, set_ids: list[str]) -> list[dict] | None:
        """权限主体能用哪些知识集。没接知识库 → None；知识库不可用抛 KnowledgeUnavailable。"""
        if self._settings is None:
            return None
        return await KnowledgeService(self._settings).readable(auth_uid, set_ids)
