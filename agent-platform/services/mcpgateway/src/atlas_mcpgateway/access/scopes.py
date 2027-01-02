from __future__ import annotations

from collections import defaultdict
from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..db.models import ALL_TOOLS, ApiKey, McpKeyScope, McpService
from ..errors import NotFound
from ..i18n import t
from .key_access import KeyAccess

__all__ = ["KeyScope", "KeyScopes", "tool_names"]


@dataclass(frozen=True)
class KeyScope:
    key: UUID
    tools: tuple[str, ...] | None = None

    @classmethod
    def of(cls, key: UUID, names: Collection[str]) -> KeyScope:
        return cls(key, None if ALL_TOOLS in names else tuple(sorted(names)))


def tool_names(tools: Collection[str] | None) -> tuple[str, ...]:
    return (ALL_TOOLS,) if tools is None else tuple(tools)


class KeyScopes:
    def __init__(self, session: AsyncSession) -> None:
        self._s = session

    async def lock(self, keys: Collection[UUID]) -> list[ApiKey]:
        await self._s.flush()
        rows = list(
            await self._s.scalars(
                select(ApiKey)
                .where(ApiKey.uuid.in_(list(keys)))
                .order_by(ApiKey.id)
                .with_for_update()
                .execution_options(populate_existing=True)
            )
        )
        gone = set(keys) - {row.uuid for row in rows}
        if gone:
            raise NotFound(t("key.missing"), key=str(min(gone)))
        return rows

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

    async def on(self, services: Collection[UUID]) -> dict[UUID, list[KeyScope]]:
        rows = await self._s.execute(
            select(McpKeyScope.service_uuid, McpKeyScope.key_uuid, McpKeyScope.tool_name).where(
                McpKeyScope.service_uuid.in_(list(services))
            )
        )
        held: dict[UUID, dict[UUID, set[str]]] = {s: defaultdict(set) for s in services}
        for service, key, tool in rows:
            held[service][key].add(tool)
        return {s: [KeyScope.of(k, names) for k, names in of.items()] for s, of in held.items()}

    async def put(self, key: UUID, held: Mapping[UUID, Collection[str]]) -> None:
        await self._s.execute(
            delete(McpKeyScope).where(
                McpKeyScope.key_uuid == key, McpKeyScope.service_uuid.in_(list(held))
            )
        )
        await self._write((key, service, names) for service, names in held.items())

    async def put_on(self, service: UUID, held: Mapping[UUID, Collection[str]]) -> None:
        await self._s.execute(
            delete(McpKeyScope).where(
                McpKeyScope.service_uuid == service, McpKeyScope.key_uuid.in_(list(held))
            )
        )
        await self._write((key, service, names) for key, names in held.items())

    async def _write(self, rows: Iterable[tuple[UUID, UUID, Collection[str]]]) -> None:
        self._s.add_all(
            McpKeyScope(key_uuid=key, service_uuid=service, tool_name=name)
            for key, service, names in rows
            for name in names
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
