from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any
from uuid import UUID

from ..agentplatform import AgentPlatform
from ..outbound import acting_as
from .models import DigitalEmployee

__all__ = ["AgentCard", "AgentDirectory"]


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
    uid: UUID | None = None
    my_level: str = "NONE"

    @property
    def is_digital_employee(self) -> bool:
        return self.auth_subject == "agent"

    @property
    def available(self) -> bool:
        return self.status == "enabled" and self.is_digital_employee

    def write_to(self, row: DigitalEmployee) -> None:
        row.available = self.available
        row.name, row.kind, row.model = self.name[:100], self.kind, self.model
        row.description = self.description
        row.agent_uid = self.uid or row.agent_uid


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
        return [c for c in map(_card, await self.atlas.list_agents(q)) if c.available]

    async def details(self, atlas_agent_ids: Sequence[str]) -> dict[str, AgentCard]:
        rows = await self.atlas.agents_by_id(list(dict.fromkeys(atlas_agent_ids)))
        return {c.atlas_agent_id: c for c in map(_card, rows)}

    async def detail(self, atlas_agent_id: str) -> AgentCard | None:
        return (await self.details([atlas_agent_id])).get(atlas_agent_id)

    async def share_use(
        self, atlas_agent_ids: Sequence[str], uids: Sequence[UUID], *, operator: UUID
    ) -> None:
        with acting_as(operator):
            await self.atlas.share_use(atlas_agent_ids, list(dict.fromkeys(uids)))
