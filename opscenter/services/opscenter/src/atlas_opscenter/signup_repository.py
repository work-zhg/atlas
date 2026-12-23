"""SignupRepository：读写自助注册的三张表（注册设置、注册记录、限频计数）。"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from .db.models import SignupCounter, SignupRecord, SignupSettingsRow

__all__ = ["SignupRepository"]


class SignupRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    # ───────────────────────────── 设置（一行）

    async def settings(self, *, lock: bool = False) -> SignupSettingsRow | None:
        stmt = select(SignupSettingsRow).order_by(SignupSettingsRow.id).limit(1)
        if lock:
            stmt = stmt.with_for_update()
        return await self._session.scalar(stmt)

    async def save_settings(self, row: SignupSettingsRow) -> None:
        self._session.add(row)
        await self._session.flush()

    # ───────────────────────────── 注册记录

    def add(self, record: SignupRecord) -> None:
        self._session.add(record)

    async def by_receipt(self, receipt_hash: str) -> SignupRecord | None:
        return await self._session.scalar(
            select(SignupRecord).where(SignupRecord.receipt_hash == receipt_hash)
        )

    async def list(
        self, *, ip: str | None, before: datetime | None, limit: int
    ) -> list[SignupRecord]:
        """从新到旧。ip：按开头找。"""
        stmt = select(SignupRecord).order_by(SignupRecord.created_at.desc(), SignupRecord.id.desc())
        if ip:
            stmt = stmt.where(SignupRecord.ip.startswith(ip.strip(), autoescape=True))
        if before:
            stmt = stmt.where(SignupRecord.created_at < before)
        return [*await self._session.scalars(stmt.limit(limit))]

    async def count_since(self, at: datetime) -> int:
        n = await self._session.scalar(
            select(func.count()).select_from(SignupRecord).where(SignupRecord.created_at >= at)
        )
        return int(n or 0)

    # ───────────────────────────── 限频计数

    async def bump(self, ip: str, kind: str, window_start: datetime) -> int:
        """这个 IP 在这个时间窗加一次，返回加完是第几次。

        ★ 单独提交：后面开通被拒绝、整个请求回滚，这一次照样算上。
        """
        table = SignupCounter.__table__
        stmt = (
            insert(table)
            .values(ip=ip, kind=kind, window_start=window_start, hits=1)
            .on_conflict_do_update(
                constraint="uk_ops_signup_counter_window", set_={"hits": table.c.hits + 1}
            )
            .returning(table.c.hits)
        )
        hits = int((await self._session.execute(stmt)).scalar_one())
        await self._session.commit()
        return hits

    async def drop_counters(self, before: datetime) -> int:
        result = await self._session.execute(
            delete(SignupCounter).where(SignupCounter.window_start < before)
        )
        await self._session.commit()
        return int(getattr(result, "rowcount", 0) or 0)
