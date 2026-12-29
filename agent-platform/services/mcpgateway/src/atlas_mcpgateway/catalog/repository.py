from __future__ import annotations

import builtins
from collections.abc import Collection
from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from ..db.models import (
    AnyService,
    AnyTool,
    McpPlatformService,
    McpPlatformTool,
    McpService,
    McpTool,
)
from ..errors import NotFound
from ..i18n import t
from ..upstream.kinds import ServiceKind

__all__ = ["ServiceRepository"]


class ServiceRepository:
    def __init__(self, session: AsyncSession, *, platform: bool = False) -> None:
        self.session = session
        self.platform = platform
        self.service_model: Any = McpPlatformService if platform else McpService
        self.tool_model: Any = McpPlatformTool if platform else McpTool

    async def list(self) -> list[AnyService]:
        model = self.service_model
        return list(await self.session.scalars(select(model).order_by(model.name)))

    async def platform_services(self) -> builtins.list[McpPlatformService]:
        return list(
            await self.session.scalars(select(McpPlatformService).order_by(McpPlatformService.name))
        )

    async def find(self, name: str) -> AnyService | None:
        row = await self.session.scalar(
            select(self.service_model).where(self.service_model.name == name)
        )
        if row is None and not self.platform:
            row = await self.find_platform(name)
        return row

    async def find_platform(self, name: str) -> McpPlatformService | None:
        return await self.session.scalar(
            select(McpPlatformService).where(McpPlatformService.name == name)
        )

    async def get(self, name: str) -> AnyService:
        return (await self.get_many([name]))[name]

    async def named(self, names: Collection[str]) -> dict[str, AnyService]:
        out: dict[str, AnyService] = {
            r.name: r
            for r in await self.session.scalars(
                select(self.service_model).where(self.service_model.name.in_(names))
            )
        }
        rest = [n for n in names if n not in out]
        if rest and not self.platform:
            found = await self.session.scalars(
                select(McpPlatformService).where(McpPlatformService.name.in_(rest))
            )
            out |= {r.name: r for r in found}
        return out

    async def get_many(self, names: Collection[str]) -> dict[str, AnyService]:
        out = await self.named(names)
        for name in names:
            if name not in out:
                raise NotFound(t("service.missing", name=name), service=name)
        return out

    def _tool_model(self, svc: AnyService) -> Any:
        return McpPlatformTool if svc.platform else McpTool

    async def tools(
        self, svc: AnyService, *, include_removed: bool = False
    ) -> builtins.list[AnyTool]:
        return (await self.tools_of([svc], include_removed=include_removed))[svc.uuid]

    async def tools_of(
        self, services: Collection[AnyService], *, include_removed: bool = False
    ) -> dict[UUID, builtins.list[AnyTool]]:
        out: dict[UUID, list[AnyTool]] = {s.uuid: [] for s in services}
        by_model: dict[Any, list[UUID]] = {}
        for s in services:
            by_model.setdefault(self._tool_model(s), []).append(s.uuid)
        # 逐个：最多两张表（租户的、平台的）
        for model, ids in by_model.items():
            stmt = select(model).where(model.service_uuid.in_(ids)).order_by(model.name)
            if not include_removed:
                stmt = stmt.where(model.removed_at.is_(None))
            for row in await self.session.scalars(stmt):
                out[row.service_uuid].append(row)
        return out

    async def find_tool(self, svc: AnyService, name: str) -> AnyTool | None:
        model = self._tool_model(svc)
        return await self.session.scalar(
            select(model).where(
                model.service_uuid == svc.uuid, model.name == name, model.removed_at.is_(None)
            )
        )

    async def tool(self, svc: AnyService, name: str) -> AnyTool:
        row = await self.find_tool(svc, name)
        if row is None:
            raise NotFound(t("tool.missing", service=svc.name, name=name), tool=name)
        return row

    async def lock(self, svc: AnyService) -> None:
        await self.session.flush()
        await self.session.refresh(svc, with_for_update=True)

    async def lock_many(self, services: Collection[AnyService]) -> None:
        await self.session.execute(
            select(self.service_model.id)
            .where(self.service_model.uuid.in_([s.uuid for s in services]))
            .order_by(self.service_model.id)
            .with_for_update()
        )

    async def claim_due(
        self, *, due: datetime, lease: datetime, now: datetime
    ) -> builtins.list[tuple[str, UUID]]:
        result = await self.session.execute(
            update(McpService)
            .where(
                McpService.kind == ServiceKind.MCP,
                McpService.status == "enabled",
                or_(McpService.fetched_at.is_(None), McpService.fetched_at < due),
                or_(McpService.refresh_claimed_at.is_(None), McpService.refresh_claimed_at < lease),
            )
            .values(refresh_claimed_at=now)
            .returning(McpService.name, McpService.tenant_uuid)
        )
        return [(r[0], r[1]) for r in result.all()]
