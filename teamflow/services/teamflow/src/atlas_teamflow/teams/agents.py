"""AgentDirectory：调 Agent 平台的智能体接口（防腐层）。

    list        本租户里这个人看得到的智能体；团队只接以数字员工为权限的（auth_subject = agent）
    details     按 id 取一批，带上这个人对它们的级别（接入人必须是 Owner）
    share_use   以接入人的身份给一批人授「使用」，已经有授权的人跳过

★ 智能体的技能、模型、知识库都在 Agent 平台里配，这里每次现读，不存；要几个一次取几个。
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any
from uuid import UUID

from ..agentplatform import AgentPlatform
from ..outbound import acting_as

__all__ = ["MCP_SERVICE", "AgentCard", "AgentDirectory"]

#: TeamFlow 在 MCP 网关登记的服务名（deploy/server/mcp-teamflow.yaml）：读表单、改表单两个工具
MCP_SERVICE = "teamflow"


@dataclass(frozen=True)
class AgentCard:
    atlas_agent_id: str
    name: str
    kind: str
    model: str | None
    auth_subject: str
    description: str | None
    status: str
    skills: list[str] = field(default_factory=list)
    #: 数字员工在用户中心的用户 id（以人为权限的智能体没有）
    uid: UUID | None = None
    #: 挂了哪些 MCP 服务：有 TeamFlow 的（MCP_SERVICE）才能自己读、改流程表单
    mcp_servers: list[str] = field(default_factory=list)
    #: 当前用户对它的级别（NONE / READ / WRITE / OWNER）
    my_level: str = "NONE"

    @property
    def is_digital_employee(self) -> bool:
        return self.auth_subject == "agent"

    @property
    def available(self) -> bool:
        return self.status == "enabled" and self.is_digital_employee

    @property
    def has_form_tools(self) -> bool:
        return MCP_SERVICE in self.mcp_servers


def _card(a: dict[str, Any]) -> AgentCard:
    return AgentCard(
        atlas_agent_id=str(a["id"]),
        name=str(a.get("name") or ""),
        kind=str(a.get("kind") or "native"),
        model=a.get("model"),
        auth_subject=str(a.get("auth_subject") or "user"),
        description=a.get("description"),
        status=str(a.get("status") or ""),
        skills=[str(x) for x in a.get("skills") or []],
        uid=_uuid(a.get("digital_employee_uid")),
        mcp_servers=[str(x) for x in a.get("mcp_servers") or []],
        my_level=str(a.get("my_level") or "NONE"),
    )


def _uuid(raw: Any) -> UUID | None:
    try:
        return UUID(str(raw)) if raw else None
    except ValueError:
        return None


class AgentDirectory:
    def __init__(self, atlas: AgentPlatform) -> None:
        self.atlas = atlas

    async def list(self, q: str | None = None) -> list[AgentCard]:
        """当前用户看得到的、以数字员工为权限的、已启用的智能体。"""
        return [c for c in map(_card, await self.atlas.list_agents(q)) if c.available]

    async def details(self, atlas_agent_ids: Sequence[str]) -> dict[str, AgentCard]:
        """{智能体 id: 卡片}；当前用户看不到的、已经删了的不在里面。"""
        rows = await self.atlas.agents_by_id(list(dict.fromkeys(atlas_agent_ids)))
        return {c.atlas_agent_id: c for c in map(_card, rows)}

    async def detail(self, atlas_agent_id: str) -> AgentCard | None:
        return (await self.details([atlas_agent_id])).get(atlas_agent_id)

    async def share_use(
        self, atlas_agent_ids: Sequence[str], uids: Sequence[UUID], *, operator: UUID
    ) -> None:
        """以 operator（接入人）的身份给这些人授「使用」。"""
        with acting_as(operator):
            await self.atlas.share_use(atlas_agent_ids, list(dict.fromkeys(uids)))
