from __future__ import annotations

import logging
from typing import Any
from uuid import UUID

from atlas_jobs import Job, JobContext, NoParams
from atlas_kmsclient import KmsClient, RewrapJob
from atlas_tenancy import SystemReason, TenantScope, TenantSweep
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from . import wiring
from .access.usercenter import UserCenter
from .db.models import ApiKey, McpPlatformService, McpService
from .db.session import get_sessionmaker
from .i18n import t
from .settings import GatewaySettings
from .upstream.gateway import UpstreamGateway

logger = logging.getLogger(__name__)

__all__ = ["KmsRewrap", "ToolRefresh", "refresh_due", "rewrap_secrets"]


async def refresh_due(
    settings: GatewaySettings,
    uc: UserCenter,
    upstream: UpstreamGateway,
) -> list[str]:
    sessionmaker = get_sessionmaker()
    with TenantScope.system(SystemReason.SWEEP):
        async with sessionmaker() as session:
            due = await wiring.catalog(session, settings, uc, upstream).claim_due()
            await session.commit()
    done: list[str] = []
    # 逐个：每个服务是一个不同的上游，各自一个事务，一个出错不影响别的
    for name, tenant in due:
        try:
            with TenantScope.enter(tenant):
                async with sessionmaker() as session:
                    catalog = wiring.catalog(session, settings, uc, upstream)
                    await catalog.refresh(await catalog.get(name))
                    await session.commit()
            done.append(name)
        except Exception:
            logger.exception("MCP 服务 %s 定期刷新失败", name)
    return done


class ToolRefresh(Job):
    type = "mcpgateway.tool_refresh"
    description = t("job.refresh")

    def __init__(
        self,
        settings: GatewaySettings,
        uc: UserCenter,
        upstream: UpstreamGateway,
    ) -> None:
        self._settings, self._uc, self._upstream = settings, uc, upstream

    async def execute(self, ctx: JobContext, params: NoParams) -> None:
        await refresh_due(self._settings, self._uc, self._upstream)


async def rewrap_secrets(kms: KmsClient) -> int:
    job = RewrapJob(kms)
    sessionmaker = get_sessionmaker()
    changed = 0

    async def fetch() -> list[tuple[UUID, UUID]]:
        async with sessionmaker() as session:
            tenants = set(
                await session.scalars(
                    select(McpService.tenant_uuid).where(
                        McpService.credential_secret_kms.is_not(None)
                    )
                )
            )
            tenants |= set(
                await session.scalars(
                    select(ApiKey.tenant_uuid).where(ApiKey.secret_kms.is_not(None))
                )
            )
            return [(t, t) for t in tenants]

    async def handle(_: UUID) -> None:
        nonlocal changed
        async with sessionmaker() as session:
            changed += await _rewrap(job, session, McpService, "credential_secret_kms")
            changed += await _rewrap(job, session, ApiKey, "secret_kms")
            await session.commit()

    await TenantSweep.each(fetch, handle)
    async with sessionmaker() as session:
        changed += await _rewrap(job, session, McpPlatformService, "credential_secret_kms")
        await session.commit()
    return changed


async def _rewrap(job: RewrapJob, session: AsyncSession, model: Any, column: str) -> int:
    rows = {
        r.uuid: r
        for r in await session.scalars(select(model).where(getattr(model, column).is_not(None)))
    }

    def save(uuid: UUID, ciphertext: str) -> None:
        setattr(rows[uuid], column, ciphertext)

    return await job.run([(u, getattr(r, column)) for u, r in rows.items()], save)


class KmsRewrap(Job):
    type = "mcpgateway.kms_rewrap"
    description = t("job.rewrap")

    def __init__(self, kms: KmsClient) -> None:
        self._kms = kms

    async def execute(self, ctx: JobContext | None, params: Any) -> None:
        await rewrap_secrets(self._kms)
