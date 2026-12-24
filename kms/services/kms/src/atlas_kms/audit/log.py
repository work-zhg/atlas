"""审计（c4-model/kms/code-audit.html）：谁、什么时候、用哪把密钥的哪个版本、做了什么、成没成。

每次加密、解密、换新、取数据密钥都记一条，被拒的也记；建密钥、轮换、改调用方这些管理操作也记在同一张
表里，按类别分。不记明文，也不记密文（不带加密上下文，所以说不出解的是哪一行）。

★ 和那次操作同步写：写不进去，这次请求就失败 —— 宁可失败，也不留没有记录的解密。
★ 用量、各版本最近一次解密都从记录里现算，不另存计数。
★ 只追加；到保留期（默认 180 天）由定时任务分批删。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, TypedDict
from uuid import UUID, uuid4

from atlas_base import utcnow
from sqlalchemy.ext.asyncio import AsyncSession

from .models import AuditAction, AuditEvent, AuditFilter, Outcome
from .repository import AuditRepository
from .usage import UsageStats

__all__ = [
    "AuditAction",
    "AuditEvent",
    "AuditFilter",
    "AuditLog",
    "Outcome",
    "RequestMeta",
]


@dataclass(frozen=True)
class RequestMeta:
    """一次请求里和审计有关的身份：入口从请求头和管理员里取。"""

    caller_code: str | None = None
    actor_uid: UUID | None = None
    actor_name: str | None = None
    tenant_uuid: UUID | None = None
    request_id: str | None = None
    instance: str | None = None


class DayUsage(TypedDict):
    """一天里成功的次数。"""

    #: UTC 日期
    date: str
    encrypt: int
    decrypt: int
    rewrap: int
    data_key: int


def _empty_counts() -> dict[str, int]:
    return {"encrypt": 0, "decrypt": 0, "rewrap": 0, "data_key": 0, "denied": 0, "failed": 0}


class AuditLog:
    def __init__(self, session: AsyncSession) -> None:
        self.repo = AuditRepository(session)

    def record(
        self,
        meta: RequestMeta,
        action: AuditAction,
        *,
        key_uuid: UUID | None = None,
        key_code: str | None = None,
        version: int | None = None,
        outcome: Outcome = Outcome.OK,
        reason: str | None = None,
        params: dict[str, Any] | None = None,
        at: datetime | None = None,
    ) -> AuditEvent:
        ev = AuditEvent(
            event_uuid=uuid4(),
            created_at=at or utcnow(),
            category=action.category,
            action=action.value,
            key_uuid=key_uuid,
            key_code=key_code,
            version=version,
            caller_code=meta.caller_code,
            actor_uid=meta.actor_uid,
            actor_name=meta.actor_name,
            tenant_uuid=meta.tenant_uuid,
            params=params,
            outcome=outcome.value,
            reason=reason,
            request_id=(meta.request_id or "")[:64] or None,
            instance=(meta.instance or "")[:64] or None,
        )
        self.repo.append(ev)
        return ev

    # ── 查

    async def query(
        self, f: AuditFilter, *, page: int = 1, size: int = 50
    ) -> tuple[list[AuditEvent], int]:
        return await self.repo.find(f, page=page, size=size)

    async def callers_seen(self, since: datetime) -> list[str]:
        """审计里出现过的调用方编码（含不在任何密钥上的）：审计页的筛选项。"""
        return await self.repo.callers_seen(since)

    # ── 用量（现算）

    async def counts(self, key_uuids: list[UUID], since: datetime) -> dict[UUID, dict[str, int]]:
        """每把密钥：成功的加密、解密、换新、数据密钥次数，被拒、失败次数。"""
        rows = await self.repo.counts(key_uuids, since)
        out = {k: _empty_counts() for k in key_uuids}
        for key_uuid, action, outcome, n in rows:
            c = out[key_uuid]
            if outcome == Outcome.OK.value:
                c[action] += int(n)
            else:
                c[outcome] += int(n)
        return out

    async def usage(
        self, key_uuid: UUID, *, since: datetime, disabled_at: dict[int, datetime]
    ) -> UsageStats:
        """since：按调用方统计从哪时起；disabled_at：停用的版本 → 什么时候停用的。"""
        return UsageStats(
            last_read=await self._last_read(key_uuid),
            denied_since=await self._denied_since(key_uuid, disabled_at),
            last_call=await self._last_call(key_uuid),
            by_caller=await self._by_caller(key_uuid, since),
        )

    async def _last_read(self, key_uuid: UUID) -> dict[int, datetime]:
        """各版本最近一次被解开（解密、换新）的时间：判断旧版本还有没有人在用。"""
        rows = await self.repo.last_read(key_uuid)
        return {int(v): t for v, t in rows if v is not None}

    async def _denied_since(self, key_uuid: UUID, since: dict[int, datetime]) -> dict[int, int]:
        """各版本自某个时刻（停用的时候）以来被拒了几次：被拒过就说明还有人在用。"""
        if not since:
            return {}
        rows = await self.repo.denied_since(key_uuid, since)
        return {int(v): int(n) for v, n in rows if v is not None}

    async def _by_caller(self, key_uuid: UUID, since: datetime) -> dict[str, dict[str, Any]]:
        """每个调用方：各操作成功次数、被拒、失败次数、最近一次调用、最常见的被拒原因。"""
        rows = await self.repo.by_caller(key_uuid, since)
        out: dict[str, dict[str, Any]] = {}
        for caller, action, outcome, reason, n, last in rows:
            c = out.setdefault(
                caller, {**_empty_counts(), "last": None, "not_granted": 0, "denied_action": None}
            )
            if outcome == Outcome.OK.value:
                c[action] += int(n)
            else:
                c[outcome] += int(n)
            if reason == "not_granted":
                c["not_granted"] += int(n)
                c["denied_action"] = action
            if c["last"] is None or last > c["last"]:
                c["last"] = last
        return out

    async def _last_call(self, key_uuid: UUID) -> dict[str, datetime]:
        """每个调用方最近一次成功调用（不限时间）。"""
        rows = await self.repo.last_call(key_uuid)
        return dict((c, t) for c, t in rows)

    async def daily(self, key_uuid: UUID, days: int, now: datetime) -> list[DayUsage]:
        """近 N 天每天成功的各操作次数（UTC 日期），没调用的日子也给 0。"""
        start = (now - timedelta(days=days - 1)).replace(hour=0, minute=0, second=0, microsecond=0)
        rows = await self.repo.count_by_day(key_uuid, start)
        by_day: dict[str, dict[str, int]] = {}
        for d, action, n in rows:
            by_day.setdefault(d.date().isoformat(), {})[action] = int(n)
        out = []
        for i in range(days):
            d = (start + timedelta(days=i)).date().isoformat()
            counts = by_day.get(d, {})
            out.append(
                DayUsage(
                    date=d,
                    encrypt=counts.get("encrypt", 0),
                    decrypt=counts.get("decrypt", 0),
                    rewrap=counts.get("rewrap", 0),
                    data_key=counts.get("data_key", 0),
                )
            )
        return out

    async def creators(self, key_uuids: list[UUID]) -> dict[UUID, str]:
        """每把密钥是谁建的（建密钥那条审计里的名字；运维命令建的没有）。"""
        rows = await self.repo.creators(key_uuids)
        return {k: n for k, n in rows if n}

    # ── 清理

    async def purge(self, before: datetime, *, batch: int = 5000) -> int:
        """删一批保留期之前的记录，返回删了几条（0 = 删完了）。分批删，不锁表。"""
        return await self.repo.delete_before(before, batch)
