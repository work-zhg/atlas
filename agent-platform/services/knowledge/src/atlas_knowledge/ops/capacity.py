"""知识库文件的存储份额（多租户设计 §9；c4-model/opscenter/code-gateway.html · CapacityApi）。

三层里知识库只有租户这一层：知识库是租户里大家共用的，没有每人上限。

    份额   运营中心给某个租户单独定的（kb_tenant_capacity）；没定过的用默认份额
           （系统参数 capacity.default_storage_mb，经应用配置库改，有修订历史）
本服务的系统参数都在 CONFIG_KEYS 里登记（检索记录的保留天数定义在 retrieval/retention.py，入库上限在
document/limits.py，设置里 param() 声明的在 settings.py）
    用量   这个租户全部文档的原文件大小之和（kb_document.file_size）
    判断   上传前：已用 + 这次的 > 份额 → 拒绝，并说明是租户份额满了

★ 只有数字，不含任何租户的内容。份额 None = 不限。
★ 两个上传同时进来可能一起越过份额一点点（没有锁）：存储份额是软上限，下一次上传就挡住了。
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from uuid import UUID

from atlas_appconfig import AppConfig, ConfigKey, param_keys
from atlas_tenancy import TenantScope
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from ..dataset.retrieval_config import HYBRID_THRESHOLDS, SEMANTIC_THRESHOLDS
from ..db.models import Document, TenantCapacity
from ..document.limits import (
    CONTEXTUAL_DOC_CHARS,
    LLM_CONCURRENCY,
    MAX_DOCUMENTS,
    MAX_SEGMENT_LENGTH,
    UPLOAD_MAX_MB,
)
from ..errors import Conflict
from ..models.embedding import DEFAULT_EMBEDDING_MODEL
from ..retrieval.retention import RETRIEVAL_LOG_DAYS
from ..settings import KnowledgeSettings

__all__ = [
    "CONFIG_KEYS",
    "DEFAULT_STORAGE_MB",
    "KnowledgeCapacity",
    "StorageQuotaExceeded",
    "TenantStorage",
]

MB = 1024 * 1024

DEFAULT_STORAGE_MB = ConfigKey(
    "capacity.default_storage_mb",
    int,
    default=0,
    description="没单独定份额的租户：知识库文件的存储（MB，0 = 不限）",
)
#: 本服务在应用配置库里登记的全部 key（系统参数，只有运营中心能改）
CONFIG_KEYS = [
    DEFAULT_STORAGE_MB,
    RETRIEVAL_LOG_DAYS,
    DEFAULT_EMBEDDING_MODEL,
    SEMANTIC_THRESHOLDS,
    HYBRID_THRESHOLDS,
    UPLOAD_MAX_MB,
    MAX_DOCUMENTS,
    MAX_SEGMENT_LENGTH,
    LLM_CONCURRENCY,
    CONTEXTUAL_DOC_CHARS,
    *param_keys(KnowledgeSettings),
]


class StorageQuotaExceeded(Conflict):
    """租户的知识库存储份额满了。"""


@dataclass(frozen=True)
class TenantStorage:
    tenant_uuid: UUID
    #: None = 不限
    quota_bytes: int | None
    #: 没单独定过，用的是默认份额
    is_default: bool
    used_bytes: int


class KnowledgeCapacity:
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self.config = AppConfig(sessions, CONFIG_KEYS)

    async def default_bytes(self) -> int | None:
        mb = await self.config.get(DEFAULT_STORAGE_MB)
        return mb * MB if mb > 0 else None

    async def usage(self, session: AsyncSession) -> TenantStorage:
        """当前租户的份额和用量。"""
        row = await session.scalar(select(TenantCapacity))
        used = await session.scalar(select(func.coalesce(func.sum(Document.file_size), 0)))
        quota = row.storage_bytes if row is not None else await self.default_bytes()
        return TenantStorage(TenantScope.require(), quota, row is None, int(used or 0))

    @staticmethod
    async def used_of(session: AsyncSession, tenants: Sequence[UUID]) -> dict[UUID, int]:
        """几个租户各用了多少，一次查；没有文件的不在结果里。跨租户时调用方在系统范围里。"""
        if not tenants:
            return {}
        rows = await session.execute(
            select(Document.tenant_uuid, func.sum(Document.file_size))
            .where(Document.tenant_uuid.in_(tenants))
            .group_by(Document.tenant_uuid)
        )
        return {t: int(n or 0) for t, n in rows}

    @staticmethod
    async def total_used(session: AsyncSession) -> int:
        """全部租户一共用了多少；调用方在系统范围里。"""
        return int(await session.scalar(select(func.sum(Document.file_size))) or 0)

    @staticmethod
    async def custom_quotas(
        session: AsyncSession, *, limit: int, offset: int
    ) -> tuple[list[TenantCapacity], int]:
        """单独定过份额的租户，最近改的在前 → (这一页, 总数)；调用方在系统范围里。"""
        total = await session.scalar(select(func.count(TenantCapacity.id)))
        rows = await session.scalars(
            select(TenantCapacity)
            .order_by(TenantCapacity.updated_at.desc(), TenantCapacity.id)
            .limit(limit)
            .offset(offset)
        )
        return list(rows), int(total or 0)

    async def check(self, session: AsyncSession, incoming: int) -> None:
        u = await self.usage(session)
        if u.quota_bytes is not None and u.used_bytes + incoming > u.quota_bytes:
            raise StorageQuotaExceeded(
                "本租户的知识库存储份额已满（租户份额）："
                f"已用 {_mb(u.used_bytes)}，这次 {_mb(incoming)}，份额 {_mb(u.quota_bytes)}",
                used_bytes=u.used_bytes,
                quota_bytes=u.quota_bytes,
            )

    async def set_quota(self, session: AsyncSession, storage_bytes: int | None, *, by: str) -> None:
        """单独给当前租户定份额（None = 不限）。"""
        row = await session.scalar(select(TenantCapacity))
        if row is None:
            row = TenantCapacity()
            session.add(row)
        row.storage_bytes = storage_bytes
        row.updated_by = by[:64]
        await session.flush()

    async def use_default(self, session: AsyncSession) -> None:
        """回到默认份额（之后改默认份额照样跟着变）。"""
        row = await session.scalar(select(TenantCapacity))
        if row is not None:
            await session.delete(row)
            await session.flush()


def _mb(n: int) -> str:
    return f"{n / MB:.1f} MB"
