from __future__ import annotations

import logging
from collections.abc import Sequence

from sqlalchemy.ext.asyncio import AsyncSession

from ..catalog.repository import ServiceRepository
from ..db.models import AnyService
from ..errors import Conflict
from .objects import DataObjectRegistry
from .scopes import KeyScopes
from .usercenter import DATA_SERVER, DATA_TOOL, NewObject, UserCenter, tool_data_id

logger = logging.getLogger(__name__)

__all__ = ["CatalogEventHandler"]


class CatalogEventHandler:
    def __init__(self, session: AsyncSession, uc: UserCenter) -> None:
        self._uc = uc
        self._objects = DataObjectRegistry(session)
        self._scopes = KeyScopes(session)
        self._services = ServiceRepository(session)

    async def service_registered(self, service: AnyService, owners: Sequence[str]) -> None:
        this = NewObject(service.name, service.display_name or service.name, tuple(owners))
        try:
            await self._uc.register(DATA_SERVER, [this])
        except Conflict:
            logger.warning("用户中心里有没人管的 McpServer %s，清掉后重新登记", service.name)
            await self._uc.drop(DATA_SERVER, [service.name])
            await self._uc.register(DATA_SERVER, [this])
        await self._objects.add(DATA_SERVER, {service.name: service.uuid})

    async def service_renamed(self, service: AnyService) -> None:
        await self._uc.rename(DATA_SERVER, service.name, service.display_name)

    async def tools_deleted(self, service: AnyService, names: Sequence[str]) -> None:
        await self._services.lock_many([service])
        await self._scopes.drop_tools(service.uuid, names)
        rows = await self._objects.find(DATA_TOOL, [tool_data_id(service.name, n) for n in names])
        if rows:
            await self._uc.drop(DATA_TOOL, [r.data_id for r in rows])
            await self._objects.remove(rows)
