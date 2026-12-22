"""DataObjectRegistry：读写 mcp_data_object —— 在用户中心登记过哪些数据对象。

授权据此知道某个工具要先登记还是直接授权、增删所有者时要同步哪些对象，不用逐个问用户中心。
"""

from __future__ import annotations

from collections.abc import Collection, Mapping
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..db.models import DATA_TOOL, McpDataObject

__all__ = ["DataObjectRegistry"]


class DataObjectRegistry:
    def __init__(self, session: AsyncSession) -> None:
        self._s = session

    async def tools_of(self, services: Collection[UUID]) -> list[McpDataObject]:
        """这些服务登记过的工具对象（McpTool）。"""
        return list(
            await self._s.scalars(
                select(McpDataObject)
                .where(
                    McpDataObject.service_uuid.in_(services), McpDataObject.data_code == DATA_TOOL
                )
                .order_by(McpDataObject.data_id)
            )
        )

    async def find(self, data_code: str, data_ids: Collection[str]) -> list[McpDataObject]:
        return list(
            await self._s.scalars(
                select(McpDataObject).where(
                    McpDataObject.data_code == data_code, McpDataObject.data_id.in_(data_ids)
                )
            )
        )

    async def add(self, data_code: str, objects: Mapping[str, UUID]) -> None:
        """记下登记过的数据对象：{数据标识: 服务}。已经记过的跳过。"""
        known = {o.data_id for o in await self.find(data_code, objects)}
        self._s.add_all(
            McpDataObject(data_code=data_code, data_id=data_id, service_uuid=service)
            for data_id, service in objects.items()
            if data_id not in known
        )
        await self._s.flush()

    async def remove(self, rows: Collection[McpDataObject]) -> None:
        await self._s.execute(
            delete(McpDataObject).where(McpDataObject.uuid.in_([r.uuid for r in rows]))
        )
