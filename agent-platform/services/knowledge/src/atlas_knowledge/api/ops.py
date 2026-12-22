"""运营接口（/ops/v1）：租户的创建、删除，容量，系统参数，系统任务。只给运营中心（先验签名）。

    PUT    /ops/v1/tenants/{tenant}                       创建（运营接口库给的）：{storage_bytes}
    DELETE /ops/v1/tenants/{tenant}                       删除（运营接口库给的），分批
    GET  /ops/v1/configs …                                系统参数（应用配置库，如默认份额）
    GET  /ops/v1/jobs …                                   系统任务（原来的 /v1/jobs）
    GET  /ops/v1/capacity                                 全平台的知识库文件用量
    GET  /ops/v1/quotas                                   默认份额，和单独定过份额的租户
                                                          （分页，带用量）
    PUT  /ops/v1/quotas/default                           改默认份额
    PUT  /ops/v1/quotas/{tenant}                          改一个租户的份额；use_default = 回到默认
    GET  /ops/v1/usage/{tenant}                           一个租户的份额和用量

★ 容量只有存储（知识库文件）一项，接口形状和 Atlas 的一样（运营中心按同一套契约调）；
  份额 null = 不限。

★ 创建、删除租户时知识库做什么：见 ops/lifecycle.py。
"""

from __future__ import annotations

import logging
from datetime import datetime
from typing import Annotated
from uuid import UUID

from atlas_jobs import JobScheduler
from atlas_opsapi import OperatorStamp, OpsGuard, OpsRoutes
from atlas_tenancy import SystemReason, TenantScope
from fastapi import APIRouter, Depends, FastAPI, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from ..db.models import Document, TenantCapacity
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
    # 存储份额：上传前判（runtime 在 lifespan 里接上它），默认份额是系统参数
    app.state.capacity = capacity = KnowledgeCapacity(get_sessionmaker())
    ops = OpsRoutes(
        guard, KnowledgeTenantLifecycle(app, capacity), config=capacity.config, jobs=jobs
    )
    ops.router.include_router(_capacity_router)
    app.include_router(ops.router)


# ───────────────────────────── 容量


class QuotaIn(BaseModel):
    """null = 不限。"""

    storage_bytes: int | None = Field(default=None, ge=0)


class TenantQuotaIn(QuotaIn):
    #: 回到默认份额（之后改默认份额照样跟着变）；为真时忽略 storage_bytes
    use_default: bool = False


class QuotaOut(BaseModel):
    storage_bytes: int | None


class UsageOut(BaseModel):
    storage_bytes: int


class TenantQuotaOut(QuotaOut):
    tenant_uuid: UUID
    usage: UsageOut
    updated_by: str
    updated_at: datetime


class QuotasOut(BaseModel):
    default: QuotaOut
    #: 这一页；最近改的在前
    tenants: list[TenantQuotaOut]
    total: int


class CapacityOut(BaseModel):
    usage: UsageOut


class TenantUsageOut(BaseModel):
    tenant_uuid: UUID
    quota: QuotaOut
    is_default: bool
    usage: UsageOut


async def _operator(request: Request) -> OperatorStamp:
    return await request.app.state.ops_guard.verify(request)  # type: ignore[no-any-return]


Operator = Annotated[OperatorStamp, Depends(_operator)]


def _cap(request: Request) -> KnowledgeCapacity:
    return request.app.state.capacity  # type: ignore[no-any-return]


Capacity = Annotated[KnowledgeCapacity, Depends(_cap)]

_capacity_router = APIRouter()


def _usage_out(u: TenantStorage) -> TenantUsageOut:
    return TenantUsageOut(
        tenant_uuid=u.tenant_uuid,
        quota=QuotaOut(storage_bytes=u.quota_bytes),
        is_default=u.is_default,
        usage=UsageOut(storage_bytes=u.used_bytes),
    )


@_capacity_router.get("/capacity", response_model=CapacityOut)
async def capacity_total(_: Operator) -> CapacityOut:
    with TenantScope.system(SystemReason.OPS):
        async with get_sessionmaker()() as session:
            used = await session.scalar(select(func.coalesce(func.sum(Document.file_size), 0)))
    return CapacityOut(usage=UsageOut(storage_bytes=int(used or 0)))


@_capacity_router.get("/quotas", response_model=QuotasOut)
async def quotas(
    _: Operator,
    cap: Capacity,
    limit: Annotated[int, Query(ge=1, le=200)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> QuotasOut:
    with TenantScope.system(SystemReason.OPS):
        async with get_sessionmaker()() as session:
            total = await session.scalar(select(func.count(TenantCapacity.id)))
            rows = list(
                await session.scalars(
                    select(TenantCapacity)
                    .order_by(TenantCapacity.updated_at.desc(), TenantCapacity.id)
                    .limit(limit)
                    .offset(offset)
                )
            )
            used = await cap.used_of(session, [r.tenant_uuid for r in rows])
    return QuotasOut(
        total=total or 0,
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


@_capacity_router.put("/quotas/default", response_model=QuotaOut)
async def set_default(body: QuotaIn, op: Operator, cap: Capacity) -> QuotaOut:
    """默认份额是系统参数 capacity.default_storage_mb：经应用配置库改（有版本和修订历史）。"""
    from ..ops.capacity import DEFAULT_STORAGE_MB

    entry = await cap.config.entry(DEFAULT_STORAGE_MB.name)
    mb = None if body.storage_bytes is None else body.storage_bytes // MB
    await cap.config.set(
        DEFAULT_STORAGE_MB.name, mb or None, expected_version=entry.item.version, by=op.who
    )
    return QuotaOut(storage_bytes=await cap.default_bytes())


@_capacity_router.put("/quotas/{tenant_uuid}", response_model=TenantUsageOut)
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


@_capacity_router.get("/usage/{tenant_uuid}", response_model=TenantUsageOut)
async def usage(tenant_uuid: UUID, _: Operator, cap: Capacity) -> TenantUsageOut:
    with TenantScope.enter(tenant_uuid):
        async with get_sessionmaker()() as session:
            return _usage_out(await cap.usage(session))
