from __future__ import annotations

from collections import defaultdict
from collections.abc import Collection, Sequence
from dataclasses import dataclass, replace
from enum import StrEnum
from typing import Literal
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..db.models import ALL_TOOLS, AnyService, ApiKey, McpKeyScope, McpService
from ..errors import Invalid, NotFound
from ..i18n import t
from .key_access import KeyAccess

__all__ = ["GrantScope", "GrantedScope", "KeyScope", "KeyScopes", "ScopeChange"]


class GrantScope(StrEnum):
    """一把 Key 在一个服务上只有一种范围。公开服务不需要授权。"""

    ALL = "all"
    TOOLS = "tools"
    NONE = "none"


type GrantedScope = Literal[GrantScope.ALL, GrantScope.TOOLS]


@dataclass(frozen=True)
class KeyScope:
    key: UUID
    scope: GrantedScope
    tools: tuple[str, ...] = ()

    @classmethod
    def of(cls, key: UUID, names: Collection[str]) -> KeyScope:
        if ALL_TOOLS in names:
            return cls(key, GrantScope.ALL)
        return cls(key, GrantScope.TOOLS, tuple(sorted(names)))


@dataclass(frozen=True)
class ScopeChange:
    service: AnyService
    scope: GrantScope
    tools: tuple[str, ...] = ()

    def checked(self, existing: Collection[str]) -> ScopeChange:
        if self.service.visibility == "public" and self.scope is not GrantScope.NONE:
            raise Invalid(t("grant.publicService"))
        if self.scope is not GrantScope.TOOLS:
            return replace(self, tools=())
        wanted = tuple(dict.fromkeys(self.tools))
        unknown = [n for n in wanted if n not in existing]
        if unknown:
            raise Invalid(t("tool.missingFrom", service=self.service.name, unknown=list(unknown)))
        if not wanted:
            raise Invalid(t("grant.selectTool"))
        return replace(self, tools=wanted)

    @property
    def names(self) -> tuple[str, ...]:
        return (ALL_TOOLS,) if self.scope is GrantScope.ALL else self.tools


class KeyScopes:
    def __init__(self, session: AsyncSession) -> None:
        self._s = session

    async def lock(self, key: ApiKey) -> ApiKey:
        await self._s.flush()
        row = await self._s.scalar(
            select(ApiKey)
            .where(ApiKey.uuid == key.uuid)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if row is None:
            raise NotFound(t("key.missing"), key=str(key.uuid))
        return row

    async def of(self, keys: Collection[UUID]) -> dict[UUID, KeyAccess]:
        if not keys:
            return {}
        rows = await self._s.execute(
            select(McpKeyScope.key_uuid, McpService.name, McpKeyScope.tool_name)
            .join(McpService, McpService.uuid == McpKeyScope.service_uuid)
            .where(McpKeyScope.key_uuid.in_(list(keys)))
        )
        held: dict[UUID, dict[str, set[str]]] = defaultdict(lambda: defaultdict(set))
        for key, service, tool in rows:
            held[key][service].add(tool)
        return {k: KeyAccess.of(held.get(k, {})) for k in keys}

    async def on_service(self, service: UUID) -> list[KeyScope]:
        rows = await self._s.execute(
            select(McpKeyScope.key_uuid, McpKeyScope.tool_name).where(
                McpKeyScope.service_uuid == service
            )
        )
        held: dict[UUID, set[str]] = defaultdict(set)
        for key, tool in rows:
            held[key].add(tool)
        return [KeyScope.of(key, names) for key, names in held.items()]

    async def put(self, key: UUID, changes: Sequence[ScopeChange]) -> None:
        await self._s.execute(
            delete(McpKeyScope).where(
                McpKeyScope.key_uuid == key,
                McpKeyScope.service_uuid.in_([c.service.uuid for c in changes]),
            )
        )
        self._s.add_all(
            McpKeyScope(key_uuid=key, service_uuid=c.service.uuid, tool_name=name)
            for c in changes
            for name in c.names
        )
        await self._s.flush()

    async def drop_tools(self, service: UUID, names: Collection[str]) -> None:
        await self._s.execute(
            delete(McpKeyScope).where(
                McpKeyScope.service_uuid == service, McpKeyScope.tool_name.in_(list(names))
            )
        )

    async def forget(self, key: UUID) -> None:
        await self._s.execute(delete(McpKeyScope).where(McpKeyScope.key_uuid == key))
