from __future__ import annotations

import logging
from datetime import datetime
from typing import Annotated
from uuid import UUID

from atlas_jobs import JobScheduler
from atlas_opsapi import OperatorName, OperatorStamp, OpsGuard, OpsRoutes
from atlas_tenancy import SystemReason, TenantScope
from fastapi import APIRouter, Depends, FastAPI, Query, Request
from pydantic import BaseModel, Field

from ..db.session import get_sessionmaker
from ..ops.capacity import MB, KnowledgeCapacity, TenantStorage
from ..ops.lifecycle import KnowledgeTenantLifecycle
from ..settings import get_settings

__all__ = ["mount_ops"]

logger = logging.getLogger(__name__)


def mount_ops(app: FastAPI, jobs: JobScheduler) -> None:
    settings = get_settings()
    key = settings.ops_api_key.get_secret_value() if settings.ops_api_key else None
    app.state.ops_guard = guard = OpsGuard(key)
    app.state.capacity = capacity = KnowledgeCapacity(get_sessionmaker())
    ops = OpsRoutes(
        guard, KnowledgeTenantLifecycle(app, capacity), config=capacity.config, jobs=jobs
    )
    ops.router.include_router(CapacityOps)
    app.include_router(ops.router)


class QuotaIn(BaseModel):
    """null = 不限。"""

    storage_bytes: int | None = Field(default=None, ge=0)


class TenantQuotaIn(QuotaIn):
    use_default: bool = False


class QuotaOut(BaseModel):
    storage_bytes: int | None


class UsageOut(BaseModel):
    storage_bytes: int


class TenantQuotaOut(QuotaOut):
    tenant_uuid: UUID
    usage: UsageOut
    updated_by: OperatorName
    updated_at: datetime


class QuotasOut(BaseModel):
    default: QuotaOut
    tenants: list[TenantQuotaOut]
    total: int


class PlatformCapacityOut(BaseModel):
    usage: UsageOut


class TenantUsageOut(BaseModel):
    tenant_uuid: UUID
    quota: QuotaOut
    is_default: bool
    usage: UsageOut


async def _operator(request: Request) -> OperatorStamp:
    return await request.app.state.ops_guard.verify(request)


Operator = Annotated[OperatorStamp, Depends(_operator)]


def _cap(request: Request) -> KnowledgeCapacity:
    return request.app.state.capacity


Capacity = Annotated[KnowledgeCapacity, Depends(_cap)]

CapacityOps = APIRouter()


def _usage_out(u: TenantStorage) -> TenantUsageOut:
    return TenantUsageOut(
        tenant_uuid=u.tenant_uuid,
        quota=QuotaOut(storage_bytes=u.quota_bytes),
        is_default=u.is_default,
        usage=UsageOut(storage_bytes=u.used_bytes),
    )


@CapacityOps.get("/capacity", response_model=PlatformCapacityOut)
async def capacity_total(_: Operator, cap: Capacity) -> PlatformCapacityOut:
    with TenantScope.system(SystemReason.OPS):
        async with get_sessionmaker()() as session:
            used = await cap.total_used(session)
    return PlatformCapacityOut(usage=UsageOut(storage_bytes=used))


@CapacityOps.get("/quotas", response_model=QuotasOut)
async def quotas(
    _: Operator,
    cap: Capacity,
    limit: Annotated[int, Query(ge=1, le=200)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> QuotasOut:
    with TenantScope.system(SystemReason.OPS):
        async with get_sessionmaker()() as session:
            rows, total = await cap.custom_quotas(session, limit=limit, offset=offset)
            used = await cap.used_of(session, [r.tenant_uuid for r in rows])
    return QuotasOut(
        total=total,
        default=QuotaOut(storage_bytes=await cap.default_bytes()),
        tenants=[
            TenantQuotaOut(
                tenant_uuid=r.tenant_uuid,
                storage_bytes=r.storage_bytes,
                usage=UsageOut(storage_bytes=used.get(r.tenant_uuid, 0)),
                updated_by=r.updated_by,
                updated_at=r.updated_at,
            )
            for r in rows
        ],
    )


@CapacityOps.put("/quotas/default", response_model=QuotaOut)
async def set_default(body: QuotaIn, op: Operator, cap: Capacity) -> QuotaOut:
    """默认配额是系统参数 capacity.default_storage_mb：经应用配置库改（有版本和修订历史）。"""
    from ..params import DEFAULT_STORAGE_MB

    entry = await cap.config.entry(DEFAULT_STORAGE_MB.name)
    mb = None if body.storage_bytes is None else body.storage_bytes // MB
    await cap.config.set(
        DEFAULT_STORAGE_MB.name, mb or None, expected_version=entry.item.version, by=op.who
    )
    return QuotaOut(storage_bytes=await cap.default_bytes())


@CapacityOps.put("/quotas/{tenant_uuid}", response_model=TenantUsageOut)
async def set_quota(
    tenant_uuid: UUID, body: TenantQuotaIn, op: Operator, cap: Capacity
) -> TenantUsageOut:
    with TenantScope.enter(tenant_uuid):
        async with get_sessionmaker()() as session:
            if body.use_default:
                await cap.use_default(session)
            else:
                await cap.set_quota(session, body.storage_bytes, by=op.who)
            await session.commit()
            return _usage_out(await cap.usage(session))


@CapacityOps.get("/usage/{tenant_uuid}", response_model=TenantUsageOut)
async def usage(tenant_uuid: UUID, _: Operator, cap: Capacity) -> TenantUsageOut:
    with TenantScope.enter(tenant_uuid):
        async with get_sessionmaker()() as session:
            return _usage_out(await cap.usage(session))
