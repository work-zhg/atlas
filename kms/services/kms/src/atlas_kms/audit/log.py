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
from enum import StrEnum
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import (
    Index,
    Integer,
    String,
    and_,
    cast,
    delete,
    func,
    or_,
    select,
)
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from ..db.base import Base, pk
from ..db.types import JSONType, UTCDateTime, UUIDType, utcnow

__all__ = [
    "AuditAction",
    "AuditEvent",
    "AuditFilter",
    "AuditLog",
    "Outcome",
    "RequestMeta",
]


class AuditAction(StrEnum):
    # 加解密
    ENCRYPT = "encrypt"
    DECRYPT = "decrypt"
    REWRAP = "rewrap"
    DATA_KEY = "data_key"
    # 密钥
    KEY_CREATE = "key_create"
    KEY_UPDATE = "key_update"
    KEY_ROTATE = "key_rotate"
    KEY_STATUS = "key_status"
    # 版本
    VERSION_DISABLE = "version_disable"
    VERSION_ENABLE = "version_enable"
    SCHEDULE_DESTROY = "schedule_destroy"
    CANCEL_DESTROY = "cancel_destroy"
    DESTROY = "destroy"
    # 调用方
    GRANT = "grant"
    REVOKE = "revoke"
    # 根密钥
    ROOT_REWRAP = "root_rewrap"

    @property
    def category(self) -> str:
        return "crypto" if self in _CRYPTO else "admin"


_CRYPTO = {AuditAction.ENCRYPT, AuditAction.DECRYPT, AuditAction.REWRAP, AuditAction.DATA_KEY}
#: 读了某个版本的（「最近一次解密」按它们算：换新也要先解开旧版本）
_READS = (AuditAction.DECRYPT.value, AuditAction.REWRAP.value)


class Outcome(StrEnum):
    OK = "ok"
    DENIED = "denied"
    FAILED = "failed"


class AuditEvent(Base):
    """审计记录：只追加。"""

    __tablename__ = "kms_audit_event"
    __table_args__ = (
        Index("ix_audit_key_time", "key_uuid", "created_at"),
        Index("ix_audit_caller_time", "caller_code", "created_at"),
        Index("ix_audit_tenant_time", "tenant_uuid", "created_at"),
        Index("ix_audit_time", "created_at"),
    )

    id: Mapped[int] = pk()
    event_uuid: Mapped[UUID] = mapped_column(UUIDType, unique=True, default=uuid4)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    #: crypto / admin
    category: Mapped[str] = mapped_column(String(8))
    action: Mapped[str] = mapped_column(String(24))
    key_uuid: Mapped[UUID | None] = mapped_column(UUIDType, nullable=True)
    #: 冗余一份，便于阅读（密钥不存在的被拒请求也照记它写的编码）
    key_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    version: Mapped[int | None] = mapped_column(Integer, nullable=True)
    #: 请求里的 X-Caller-App（不在任何密钥上的也照记）
    caller_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    #: 人：管理操作必有；加解密时请求里有 X-Uid 就记
    actor_uid: Mapped[UUID | None] = mapped_column(UUIDType, nullable=True)
    #: 人的名字（冗余一份，便于阅读，不用再问用户中心）
    actor_name: Mapped[str | None] = mapped_column(String(64), nullable=True)
    #: 请求头 X-Tenant-Id，有就记
    tenant_uuid: Mapped[UUID | None] = mapped_column(UUIDType, nullable=True)
    #: 管理操作的参数摘要；加解密不记（换新记一下换到哪个版本）
    params: Mapped[dict[str, Any] | None] = mapped_column(JSONType, nullable=True)
    outcome: Mapped[str] = mapped_column(String(8))
    #: 被拒、失败的内部原因，例如 version_pending_destroy、not_granted
    reason: Mapped[str | None] = mapped_column(String(64), nullable=True)
    request_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    #: 哪个副本处理的
    instance: Mapped[str | None] = mapped_column(String(64), nullable=True)


@dataclass(frozen=True)
class RequestMeta:
    """一次请求里和审计有关的身份：入口从请求头和管理员里取。"""

    caller_code: str | None = None
    actor_uid: UUID | None = None
    actor_name: str | None = None
    tenant_uuid: UUID | None = None
    request_id: str | None = None
    instance: str | None = None


@dataclass(frozen=True)
class AuditFilter:
    key_uuid: UUID | None = None
    key_code: str | None = None
    caller: str | None = None
    actor_uid: UUID | None = None
    action: str | None = None
    #: crypto / admin
    category: str | None = None
    #: ok / denied / failed / bad（被拒或失败）
    outcome: str | None = None
    tenant_uuid: UUID | None = None
    since: datetime | None = None
    until: datetime | None = None
    #: 人名、请求号、租户（uuid 前缀）
    q: str | None = None


_COUNTED = ("encrypt", "decrypt", "rewrap", "data_key")


def _empty_counts() -> dict[str, int]:
    return {"encrypt": 0, "decrypt": 0, "rewrap": 0, "data_key": 0, "denied": 0, "failed": 0}


class AuditLog:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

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
        self.session.add(ev)
        return ev

    # ── 查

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

    async def query(
        self, f: AuditFilter, *, page: int = 1, size: int = 50
    ) -> tuple[list[AuditEvent], int]:
        w = self._where(f)
        total = int(
            await self.session.scalar(select(func.count()).select_from(AuditEvent).where(*w)) or 0
        )
        rows = await self.session.scalars(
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
            await self.session.scalars(
                select(AuditEvent.caller_code)
                .where(AuditEvent.caller_code.is_not(None), AuditEvent.created_at >= since)
                .distinct()
                .order_by(AuditEvent.caller_code)
            )
        )

    # ── 用量（现算）

    async def counts(self, key_uuids: list[UUID], since: datetime) -> dict[UUID, dict[str, int]]:
        """每把密钥：成功的加密、解密、换新、数据密钥次数，被拒、失败次数。"""
        rows = (
            await self.session.execute(
                select(AuditEvent.key_uuid, AuditEvent.action, AuditEvent.outcome, func.count())
                .where(
                    AuditEvent.key_uuid.in_(key_uuids),
                    AuditEvent.category == "crypto",
                    AuditEvent.created_at >= since,
                )
                .group_by(AuditEvent.key_uuid, AuditEvent.action, AuditEvent.outcome)
            )
        ).all()
        out = {k: _empty_counts() for k in key_uuids}
        for key_uuid, action, outcome, n in rows:
            c = out[key_uuid]
            if outcome == Outcome.OK.value:
                c[action] += int(n)
            else:
                c[outcome] += int(n)
        return out

    async def last_read(self, key_uuid: UUID) -> dict[int, datetime]:
        """各版本最近一次被解开（解密、换新）的时间：判断旧版本还有没有人在用。"""
        rows = (
            await self.session.execute(
                select(AuditEvent.version, func.max(AuditEvent.created_at))
                .where(
                    AuditEvent.key_uuid == key_uuid,
                    AuditEvent.action.in_(_READS),
                    AuditEvent.outcome == Outcome.OK.value,
                )
                .group_by(AuditEvent.version)
            )
        ).all()
        return {int(v): t for v, t in rows if v is not None}

    async def denied_since(self, key_uuid: UUID, since: dict[int, datetime]) -> dict[int, int]:
        """各版本自某个时刻（停用的时候）以来被拒了几次：被拒过就说明还有人在用。"""
        if not since:
            return {}
        conds = [
            and_(AuditEvent.version == v, AuditEvent.created_at >= t) for v, t in since.items()
        ]
        rows = (
            await self.session.execute(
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
        return {int(v): int(n) for v, n in rows if v is not None}

    async def by_caller(self, key_uuid: UUID, since: datetime) -> dict[str, dict[str, Any]]:
        """每个调用方：各操作成功次数、被拒、失败次数、最近一次调用、最常见的被拒原因。"""
        rows = (
            await self.session.execute(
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

    async def last_call(self, key_uuid: UUID) -> dict[str, datetime]:
        """每个调用方最近一次成功调用（不限时间）。"""
        rows = (
            await self.session.execute(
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
        return dict((c, t) for c, t in rows)

    async def daily(self, key_uuid: UUID, days: int, now: datetime) -> list[dict[str, Any]]:
        """近 N 天每天成功的各操作次数（UTC 日期），没调用的日子也给 0。"""
        start = (now - timedelta(days=days - 1)).replace(hour=0, minute=0, second=0, microsecond=0)
        day = func.date_trunc("day", AuditEvent.created_at)
        rows = (
            await self.session.execute(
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
        by_day: dict[str, dict[str, int]] = {}
        for d, action, n in rows:
            by_day.setdefault(d.date().isoformat(), {})[action] = int(n)
        out = []
        for i in range(days):
            d = (start + timedelta(days=i)).date().isoformat()
            counts = by_day.get(d, {})
            out.append({"date": d, **{a: counts.get(a, 0) for a in _COUNTED}})
        return out

    async def creators(self, key_uuids: list[UUID]) -> dict[UUID, str]:
        """每把密钥是谁建的（建密钥那条审计里的名字；运维命令建的没有）。"""
        rows = (
            await self.session.execute(
                select(AuditEvent.key_uuid, AuditEvent.actor_name).where(
                    AuditEvent.key_uuid.in_(key_uuids),
                    AuditEvent.action == AuditAction.KEY_CREATE.value,
                    AuditEvent.outcome == Outcome.OK.value,
                )
            )
        ).all()
        return {k: n for k, n in rows if n}

    # ── 清理

    async def purge(self, before: datetime, *, batch: int = 5000) -> int:
        """删一批保留期之前的记录，返回删了几条（0 = 删完了）。分批删，不锁表。"""
        ids = select(AuditEvent.id).where(AuditEvent.created_at < before).limit(batch)
        res = await self.session.execute(
            delete(AuditEvent)
            .where(AuditEvent.id.in_(ids.scalar_subquery()))
            .execution_options(synchronize_session=False)
        )
        return int(res.rowcount or 0)  # type: ignore[attr-defined]
