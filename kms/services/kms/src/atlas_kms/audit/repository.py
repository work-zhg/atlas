"""AuditRepository：只追加写审计（kms_audit_event）；按条件分页查、分组统计；按时间分批删。"""

from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence
from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import String, and_, cast, delete, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from .models import READS, AuditAction, AuditEvent, AuditFilter, Outcome

__all__ = ["AuditRepository"]


class AuditRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    def append(self, event: AuditEvent) -> None:
        self._session.add(event)

    # ───────────────────────────── 按条件查

    def _where(self, f: AuditFilter) -> list[Any]:
        w: list[Any] = []
        if f.key_uuid:
            w.append(AuditEvent.key_uuid == f.key_uuid)
        if f.key_code:
            w.append(AuditEvent.key_code == f.key_code)
        if f.caller:
            w.append(AuditEvent.caller_code == f.caller)
        if f.actor_uid:
            w.append(AuditEvent.actor_uid == f.actor_uid)
        if f.action:
            w.append(AuditEvent.action == f.action)
        if f.category:
            w.append(AuditEvent.category == f.category)
        if f.outcome == "bad":
            w.append(AuditEvent.outcome != Outcome.OK.value)
        elif f.outcome:
            w.append(AuditEvent.outcome == f.outcome)
        if f.tenant_uuid:
            w.append(AuditEvent.tenant_uuid == f.tenant_uuid)
        if f.since:
            w.append(AuditEvent.created_at >= f.since)
        if f.until:
            w.append(AuditEvent.created_at < f.until)
        if f.q and (q := f.q.strip()):
            like = f"%{q}%"
            w.append(
                or_(
                    AuditEvent.request_id.ilike(like),
                    AuditEvent.actor_name.ilike(like),
                    cast(AuditEvent.tenant_uuid, String).ilike(like),
                )
            )
        return w

    async def find(self, f: AuditFilter, *, page: int, size: int) -> tuple[list[AuditEvent], int]:
        w = self._where(f)
        total = int(
            await self._session.scalar(select(func.count()).select_from(AuditEvent).where(*w)) or 0
        )
        rows = await self._session.scalars(
            select(AuditEvent)
            .where(*w)
            .order_by(AuditEvent.created_at.desc(), AuditEvent.id.desc())
            .offset((page - 1) * size)
            .limit(size)
        )
        return list(rows), total

    async def callers_seen(self, since: datetime) -> list[str]:
        """审计里出现过的调用方编码（含不在任何密钥上的）：审计页的筛选项。"""
        return list(
            await self._session.scalars(
                select(AuditEvent.caller_code)
                .where(AuditEvent.caller_code.is_not(None), AuditEvent.created_at >= since)
                .distinct()
                .order_by(AuditEvent.caller_code)
            )
        )

    # ───────────────────────────── 分组统计

    async def counts(self, key_uuids: Collection[UUID], since: datetime) -> Sequence[Any]:
        """[(密钥, 操作, 结果, 次数)]。"""
        return (
            await self._session.execute(
                select(AuditEvent.key_uuid, AuditEvent.action, AuditEvent.outcome, func.count())
                .where(
                    AuditEvent.key_uuid.in_(key_uuids),
                    AuditEvent.category == "crypto",
                    AuditEvent.created_at >= since,
                )
                .group_by(AuditEvent.key_uuid, AuditEvent.action, AuditEvent.outcome)
            )
        ).all()

    async def last_read(self, key_uuid: UUID) -> Sequence[Any]:
        """[(版本, 最近一次成功解开的时间)]。"""
        return (
            await self._session.execute(
                select(AuditEvent.version, func.max(AuditEvent.created_at))
                .where(
                    AuditEvent.key_uuid == key_uuid,
                    AuditEvent.action.in_(READS),
                    AuditEvent.outcome == Outcome.OK.value,
                )
                .group_by(AuditEvent.version)
            )
        ).all()

    async def denied_since(self, key_uuid: UUID, since: Mapping[int, datetime]) -> Sequence[Any]:
        """[(版本, 自各自那个时刻以来被拒几次)]。"""
        conds = [
            and_(AuditEvent.version == v, AuditEvent.created_at >= t) for v, t in since.items()
        ]
        return (
            await self._session.execute(
                select(AuditEvent.version, func.count())
                .where(
                    AuditEvent.key_uuid == key_uuid,
                    AuditEvent.category == "crypto",
                    AuditEvent.outcome == Outcome.DENIED.value,
                    or_(*conds),
                )
                .group_by(AuditEvent.version)
            )
        ).all()

    async def by_caller(self, key_uuid: UUID, since: datetime) -> Sequence[Any]:
        """[(调用方, 操作, 结果, 原因, 次数, 最近一次)]。"""
        return (
            await self._session.execute(
                select(
                    AuditEvent.caller_code,
                    AuditEvent.action,
                    AuditEvent.outcome,
                    AuditEvent.reason,
                    func.count(),
                    func.max(AuditEvent.created_at),
                )
                .where(
                    AuditEvent.key_uuid == key_uuid,
                    AuditEvent.category == "crypto",
                    AuditEvent.caller_code.is_not(None),
                    AuditEvent.created_at >= since,
                )
                .group_by(
                    AuditEvent.caller_code,
                    AuditEvent.action,
                    AuditEvent.outcome,
                    AuditEvent.reason,
                )
            )
        ).all()

    async def last_call(self, key_uuid: UUID) -> Sequence[Any]:
        """[(调用方, 最近一次成功调用)]。"""
        return (
            await self._session.execute(
                select(AuditEvent.caller_code, func.max(AuditEvent.created_at))
                .where(
                    AuditEvent.key_uuid == key_uuid,
                    AuditEvent.category == "crypto",
                    AuditEvent.outcome == Outcome.OK.value,
                    AuditEvent.caller_code.is_not(None),
                )
                .group_by(AuditEvent.caller_code)
            )
        ).all()

    async def count_by_day(self, key_uuid: UUID, start: datetime) -> Sequence[Any]:
        """[(哪天, 操作, 成功次数)]，从 start 起。"""
        day = func.date_trunc("day", AuditEvent.created_at)
        return (
            await self._session.execute(
                select(day, AuditEvent.action, func.count())
                .where(
                    AuditEvent.key_uuid == key_uuid,
                    AuditEvent.category == "crypto",
                    AuditEvent.outcome == Outcome.OK.value,
                    AuditEvent.created_at >= start,
                )
                .group_by(day, AuditEvent.action)
            )
        ).all()

    async def creators(self, key_uuids: Collection[UUID]) -> Sequence[Any]:
        """[(密钥, 建它的人)]。"""
        return (
            await self._session.execute(
                select(AuditEvent.key_uuid, AuditEvent.actor_name).where(
                    AuditEvent.key_uuid.in_(key_uuids),
                    AuditEvent.action == AuditAction.KEY_CREATE.value,
                    AuditEvent.outcome == Outcome.OK.value,
                )
            )
        ).all()

    # ───────────────────────────── 清理

    async def delete_before(self, at: datetime, batch: int) -> int:
        """删一批，返回删了几条；分批删，不锁表。"""
        ids = select(AuditEvent.id).where(AuditEvent.created_at < at).limit(batch)
        res = await self._session.execute(
            delete(AuditEvent)
            .where(AuditEvent.id.in_(ids.scalar_subquery()))
            .execution_options(synchronize_session=False)
        )
        return int(res.rowcount or 0)  # type: ignore[attr-defined]
