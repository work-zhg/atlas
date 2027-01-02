from __future__ import annotations

import builtins
from collections.abc import Collection
from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import delete, or_, select, update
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

    async def list(self, *, drafts: bool = False) -> list[AnyService]:
        model = self.service_model
        stmt = select(model).order_by(model.name)
        if not drafts:
            stmt = stmt.where(model.status != "draft")
        return list(await self.session.scalars(stmt))

    async def platform_services(self) -> builtins.list[McpPlatformService]:
        return list(
            await self.session.scalars(select(McpPlatformService).order_by(McpPlatformService.name))
        )

    async def find(self, name: str, *, drafts: bool = False) -> AnyService | None:
        return (await self.named([name], drafts=drafts)).get(name)

    async def get(self, name: str, *, drafts: bool = False) -> AnyService:
        row = await self.find(name, drafts=drafts)
        if row is None:
            raise NotFound(t("service.missing", name=name), service=name)
        return row

    async def named(self, names: Collection[str], *, drafts: bool = False) -> dict[str, AnyService]:
        model = self.service_model
        stmt = select(model).where(model.name.in_(names))
        if not drafts:
            stmt = stmt.where(model.status != "draft")
        out: dict[str, AnyService] = {r.name: r for r in await self.session.scalars(stmt)}
        rest = [n for n in names if n not in out]
        if rest and not self.platform:
            found = await self.session.scalars(
                select(McpPlatformService).where(McpPlatformService.name.in_(rest))
            )
            out |= {r.name: r for r in found}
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

    async def tools_named(self, svc: AnyService, names: Collection[str]) -> builtins.list[AnyTool]:
        model = self._tool_model(svc)
        found = {
            row.name: row
            for row in await self.session.scalars(
                select(model).where(
                    model.service_uuid == svc.uuid,
                    model.name.in_(names),
                    model.removed_at.is_(None),
                )
            )
        }
        missing = [n for n in names if n not in found]
        if missing:
            raise NotFound(t("tool.missing", service=svc.name, name=missing[0]), tool=missing[0])
        return [found[n] for n in names]

    async def remove(self, svc: AnyService) -> None:
        model = self._tool_model(svc)
        await self.session.execute(delete(model).where(model.service_uuid == svc.uuid))
        await self.session.delete(svc)
        await self.session.flush()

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
