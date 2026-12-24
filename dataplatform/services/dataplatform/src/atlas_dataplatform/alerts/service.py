"""Alerts：记一条告警、查告警。"""

from __future__ import annotations

import logging
from datetime import date
from uuid import UUID

from atlas_base import utcnow, uuid7
from atlas_servicekit import affected
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from ..db.session import Sessions
from .model import Alert, AlertKind

__all__ = ["Alerts"]

logger = logging.getLogger(__name__)


class Alerts:
    def __init__(self, sessions: Sessions) -> None:
        self._sessions = sessions

    async def add(
        self,
        kind: AlertKind,
        message: str,
        *,
        dedupe_key: str,
        biz_date: date | None = None,
        batch_uuid: UUID | None = None,
    ) -> bool:
        """返回是不是第一次记。"""
        async with self._sessions() as s, s.begin():
            return await self.add_in(
                s,
                kind,
                message,
                dedupe_key=dedupe_key,
                biz_date=biz_date,
                batch_uuid=batch_uuid,
            )

    @staticmethod
    async def add_in(
        session: AsyncSession,
        kind: AlertKind,
        message: str,
        *,
        dedupe_key: str,
        biz_date: date | None = None,
        batch_uuid: UUID | None = None,
    ) -> bool:
        """和引起它的那次改动在同一个事务里记。"""
        now = utcnow()
        result = await session.execute(
            insert(Alert)
            .values(
                alert_uuid=uuid7(),
                kind=kind.value,
                message=message,
                biz_date=biz_date,
                batch_uuid=batch_uuid,
                dedupe_key=f"{kind.value}:{dedupe_key}",
                created_at=now,
                updated_at=now,
            )
            .on_conflict_do_nothing(index_elements=[Alert.dedupe_key])
        )
        first = affected(result) == 1
        if first:
            logger.warning("数据平台告警 [%s] %s", kind.value, message)
        return first

    async def list(self, *, offset: int, limit: int) -> tuple[list[Alert], int]:
        async with self._sessions() as s:
            total = await s.scalar(select(func.count()).select_from(Alert))
            rows = await s.scalars(
                select(Alert).order_by(Alert.id.desc()).offset(offset).limit(limit)
            )
            return [*rows], total or 0
