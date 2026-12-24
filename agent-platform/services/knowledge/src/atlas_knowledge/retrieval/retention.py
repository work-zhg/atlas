"""检索记录的保留期：kb_retrieval（检索漏斗）、kb_query_log（召回测试里的「最近检索」）。

每天删一次超过保留期的（全部租户，系统范围），保留天数是系统参数（运营中心改）。

★ 原先不清：查得多的时候一天就是几个 GB（多知识集压测 2026-12-15：一条检索记录约 12.7 KB，
  按 10 rps 算一天约 11 GB）。
"""

from __future__ import annotations

from datetime import timedelta

from atlas_appconfig import ConfigKey
from atlas_base import utcnow
from atlas_servicekit import affected
from atlas_tenancy import SystemReason, TenantScope
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from ..db.models import QueryLog, Retrieval

__all__ = ["RETRIEVAL_LOG_DAYS", "cleanup"]

RETRIEVAL_LOG_DAYS = ConfigKey(
    "retention.retrieval_log_days",
    int,
    default=30,
    description="检索记录（检索漏斗、召回测试里的「最近检索」）保留几天；0 = 一直保留",
)
#: 一个事务删多少行（别长时间锁表）
_BATCH = 5000


async def cleanup(sessions: async_sessionmaker[AsyncSession], days: int) -> int:
    """删掉 days 天以前的检索记录。→ 删了几行。"""
    if days <= 0:
        return 0
    cutoff = utcnow() - timedelta(days=days)
    total = 0
    with TenantScope.system(SystemReason.SWEEP):
        for model in (QueryLog, Retrieval):
            while True:
                async with sessions() as s:
                    batch = select(model.id).where(model.created_at < cutoff).limit(_BATCH)
                    result = await s.execute(delete(model).where(model.id.in_(batch)))
                    await s.commit()
                n = affected(result)
                total += n
                if n < _BATCH:
                    break
    return total
