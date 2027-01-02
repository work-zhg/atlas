from __future__ import annotations

import logging
import time
from contextlib import nullcontext
from uuid import UUID

from atlas_base import utcnow
from atlas_tenancy import TenantScope
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from ..db.models import AnyService, McpPlatformService, McpService
from ..upstream.problems import ConnectProblem

__all__ = ["CallHealth", "ServiceHealth"]

logger = logging.getLogger(__name__)

FAILURES_TO_MARK = 3
RECORD_EVERY_S = 60.0


class ServiceHealth:
    @staticmethod
    def failed(service: AnyService, problem: ConnectProblem) -> None:
        service.failure_count += 1
        service.failure_kind = problem
        certain = problem.about_credential or service.failure_count >= FAILURES_TO_MARK
        if service.failing_since is None and certain:
            service.failing_since = utcnow()
            logger.warning("MCP 服务 %s 连接失败：%s", service.name, problem.value)

    @staticmethod
    def recovered(service: AnyService) -> None:
        if service.failing_since is not None:
            logger.info("MCP 服务 %s 恢复了", service.name)
        service.failing_since = service.failure_kind = None
        service.failure_count = 0


class CallHealth:
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions
        self._recorded: dict[UUID, float] = {}

    async def failed(self, service: AnyService, problem: ConnectProblem) -> None:
        if service.failing_since is None and self._due(service.uuid):
            await self._record(service, problem)

    async def succeeded(self, service: AnyService) -> None:
        if service.failure_count:
            self._recorded.pop(service.uuid, None)
            await self._record(service, None)

    def _due(self, service: UUID) -> bool:
        now = time.monotonic()
        if now - self._recorded.get(service, -RECORD_EVERY_S) < RECORD_EVERY_S:
            return False
        if len(self._recorded) > 10_000:
            self._recorded.clear()
        self._recorded[service] = now
        return True

    async def _record(self, service: AnyService, problem: ConnectProblem | None) -> None:
        scope = (
            TenantScope.enter(service.tenant_uuid)
            if isinstance(service, McpService)
            else nullcontext()
        )
        with scope:
            async with self._sessions() as session:
                row = await session.get(type(service), service.id, with_for_update=True)
                if not isinstance(row, McpService | McpPlatformService):
                    return
                if problem is None:
                    ServiceHealth.recovered(row)
                else:
                    ServiceHealth.failed(row, problem)
                await session.commit()
