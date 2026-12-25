"""ServiceRepository：读写 mcp_service、mcp_tool，平台服务读写 mcp_platform_*。

    租户的   ServiceRepository(session)：list 只有本租户的；find、get 先在本租户找，没有再找平台服务
            （名字全平台保留，不会撞）
    平台的   ServiceRepository(session, platform=True)：只认平台服务（运维命令行登记）

★ 领租约是一条 UPDATE … RETURNING；写定义前 SELECT … FOR UPDATE 重读，多副本的刷新串行。
★ 平台表不归租户：在哪个租户里（或没有租户）都查得到，不需要进系统范围。
"""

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
from ..upstream.kinds import ServiceKind

__all__ = ["ServiceRepository"]


class ServiceRepository:
    def __init__(self, session: AsyncSession, *, platform: bool = False) -> None:
        self.session = session
        self.platform = platform
        #: 这个仓储新建服务、工具时用的类
        self.service_model: Any = McpPlatformService if platform else McpService
        self.tool_model: Any = McpPlatformTool if platform else McpTool

    async def list(self) -> list[AnyService]:
        """本租户的服务（平台仓储：全部平台服务）。不含平台服务：要的话另调 platform_services。"""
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
        """{服务名: 服务}：先在本租户找，剩下的找平台服务；不存在的不在里面。"""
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
        """同 named，有一个不存在就 NotFound。"""
        out = await self.named(names)
        for name in names:
            if name not in out:
                raise NotFound(f"MCP 服务 {name} 不存在", service=name)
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
        """{服务 uuid: 工具（按名字排）}。租户的服务、平台服务各一条查询。"""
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

    async def tool(self, svc: AnyService, name: str) -> AnyTool:
        model = self._tool_model(svc)
        row = await self.session.scalar(
            select(model).where(
                model.service_uuid == svc.uuid, model.name == name, model.removed_at.is_(None)
            )
        )
        if row is None:
            raise NotFound(f"MCP 服务 {svc.name} 上没有工具 {name}", tool=name)
        return row

    async def lock(self, svc: AnyService) -> None:
        """锁住服务行并重新读一遍（别的实例可能刚刷新过）。先 flush：重读会覆盖没写下去的改动。"""
        await self.session.flush()
        await self.session.refresh(svc, with_for_update=True)

    async def lock_many(self, services: Collection[AnyService]) -> None:
        """按固定顺序锁住这些服务行，到事务结束。"""
        await self.session.execute(
            select(self.service_model.id)
            .where(self.service_model.uuid.in_([s.uuid for s in services]))
            .order_by(self.service_model.id)
            .with_for_update()
        )

    async def claim_due(
        self, *, due: datetime, lease: datetime, now: datetime
    ) -> builtins.list[tuple[str, UUID]]:
        """领到期的 MCP 代理（写租约时间 = 领取）。→ [(服务名, 租户)]。

        ★ 只领租户的：平台服务只能登记 REST、gRPC 转换（工具在登记时定好），没有要拉的定义。
        """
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
