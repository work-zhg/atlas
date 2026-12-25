from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, TypedDict
from uuid import UUID, uuid4

from atlas_base import utcnow
from sqlalchemy.ext.asyncio import AsyncSession

from .models import AuditAction, AuditEvent, AuditFilter, Outcome
from .repository import AuditRepository
from .usage import UsageCounts, UsageStats, usage_counts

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
    caller_code: str | None = None
    actor_uid: UUID | None = None
    actor_name: str | None = None
    tenant_uuid: UUID | None = None
    request_id: str | None = None
    instance: str | None = None


class DayUsage(TypedDict):
    """一天里成功的次数。"""

    date: str
    encrypt: int
    decrypt: int
    rewrap: int
    data_key: int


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

    async def query(
        self, f: AuditFilter, *, page: int = 1, size: int = 50
    ) -> tuple[list[AuditEvent], int]:
        return await self.repo.find(f, page=page, size=size)

    async def callers_seen(self, since: datetime) -> list[str]:
        return await self.repo.callers_seen(since)

    async def counts(self, key_uuids: list[UUID], since: datetime) -> dict[UUID, UsageCounts]:
        rows = await self.repo.counts(key_uuids, since)
        found: dict[UUID, dict[str, int]] = {k: {} for k in key_uuids}
        for key_uuid, action, outcome, n in rows:
            c = found[key_uuid]
            what = action if outcome == Outcome.OK.value else outcome
            c[what] = c.get(what, 0) + int(n)
        return {k: usage_counts(c) for k, c in found.items()}

    async def usage(
        self, key_uuid: UUID, *, since: datetime, disabled_at: dict[int, datetime]
    ) -> UsageStats:
        return UsageStats(
            last_read=await self._last_read(key_uuid),
            denied_since=await self._denied_since(key_uuid, disabled_at),
            last_call=await self._last_call(key_uuid),
            by_caller=await self._by_caller(key_uuid, since),
        )

    async def _last_read(self, key_uuid: UUID) -> dict[int, datetime]:
        rows = await self.repo.last_read(key_uuid)
        return {int(v): t for v, t in rows if v is not None}

    async def _denied_since(self, key_uuid: UUID, since: dict[int, datetime]) -> dict[int, int]:
        if not since:
            return {}
        rows = await self.repo.denied_since(key_uuid, since)
        return {int(v): int(n) for v, n in rows if v is not None}

    async def _by_caller(self, key_uuid: UUID, since: datetime) -> dict[str, dict[str, Any]]:
        rows = await self.repo.by_caller(key_uuid, since)
        out: dict[str, dict[str, Any]] = {}
        for caller, action, outcome, reason, n, last in rows:
            c = out.setdefault(
                caller, {**usage_counts({}), "last": None, "not_granted": 0, "denied_action": None}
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
        rows = await self.repo.last_call(key_uuid)
        return dict((c, t) for c, t in rows)

    async def daily(self, key_uuid: UUID, days: int, now: datetime) -> list[DayUsage]:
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
        rows = await self.repo.creators(key_uuids)
        return {k: n for k, n in rows if n}

    async def purge(self, before: datetime, *, batch: int = 5000) -> int:
        return await self.repo.delete_before(before, batch)
