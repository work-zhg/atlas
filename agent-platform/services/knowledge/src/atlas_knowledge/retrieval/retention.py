from __future__ import annotations

from datetime import timedelta

from atlas_appconfig import ConfigKey
from atlas_base import utcnow
from atlas_servicekit import affected
from atlas_tenancy import SystemReason, TenantScope
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from ..db.models import QueryLog, Retrieval
from ..i18n import t

__all__ = ["RETRIEVAL_LOG_DAYS", "cleanup"]

RETRIEVAL_LOG_DAYS = ConfigKey(
    "retention.retrieval_log_days",
    int,
    default=30,
    description=t("param.logDays"),
)
_BATCH = 5000


async def cleanup(sessions: async_sessionmaker[AsyncSession], days: int) -> int:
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
