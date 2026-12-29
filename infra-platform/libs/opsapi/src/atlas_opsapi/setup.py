from __future__ import annotations

import logging
from abc import ABC, abstractmethod
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any, ClassVar, TypedDict
from uuid import UUID

import sqlalchemy as sa
from atlas_appconfig.db import affected
from atlas_base import clipped, dump_text, load_text, spelled, uuid7
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from .db import setup_table
from .i18n import t
from .stamp import OperatorStamp

__all__ = [
    "SetupContext",
    "SetupItem",
    "SetupLedger",
    "SetupOutcome",
    "SetupRunner",
    "SetupStatus",
    "TenantBasics",
]

logger = logging.getLogger(__name__)

_NOTE_MAX = 500


class SetupStatus(StrEnum):
    DONE = "DONE"
    SKIPPED = "SKIPPED"
    ALREADY = "ALREADY"


class SetupOutcomeOut(TypedDict):
    item: str
    status: SetupStatus
    note: str
    translations: dict[str, dict[str, str]]


@dataclass(frozen=True)
class SetupOutcome:
    item: str
    status: SetupStatus
    note: str = ""
    ref: str | None = None

    @classmethod
    def done(cls, item: str, note: str = "", *, ref: str | None = None) -> SetupOutcome:
        return cls(item, SetupStatus.DONE, clipped(note, _NOTE_MAX), ref)

    @classmethod
    def skipped(cls, item: str, reason: str) -> SetupOutcome:
        return cls(item, SetupStatus.SKIPPED, clipped(reason, _NOTE_MAX))

    def view(self) -> SetupOutcomeOut:
        return {
            "item": self.item,
            "status": self.status,
            "note": str(self.note),
            "translations": spelled(note=self.note),
        }


@dataclass(frozen=True)
class TenantBasics:
    admin_uuid: UUID | None = None
    admin_account: str | None = None
    apps: tuple[str, ...] = ()

    @classmethod
    def parse(cls, raw: Any) -> TenantBasics:
        if raw is None:
            return cls()
        if not isinstance(raw, Mapping):
            raise ValueError(t("create.basicsNotObject"))
        admin = raw.get("admin_uuid")
        apps = raw.get("apps") or []
        if not isinstance(apps, list) or not all(isinstance(a, str) for a in apps):
            raise ValueError(t("create.appsNotList"))
        account = raw.get("admin_account")
        return cls(
            admin_uuid=UUID(str(admin)) if admin else None,
            admin_account=str(account) if account else None,
            apps=tuple(apps),
        )


@dataclass(frozen=True)
class SetupContext:
    tenant_uuid: UUID
    basics: TenantBasics = field(default_factory=TenantBasics)
    stamp: OperatorStamp = field(default_factory=OperatorStamp)

    @property
    def admin_uuid(self) -> UUID | None:
        return self.basics.admin_uuid


class SetupItemOut(TypedDict):
    code: str
    name: str
    description: str
    default_on: bool


class SetupItem(ABC):
    code: ClassVar[str]
    name: ClassVar[str]
    description: ClassVar[str] = ""
    default_on: ClassVar[bool] = True

    @abstractmethod
    async def run(self, ctx: SetupContext) -> SetupOutcome: ...

    def view(self) -> SetupItemOut:
        return {
            "code": self.code,
            "name": self.name,
            "description": self.description,
            "default_on": self.default_on,
        }


@dataclass(frozen=True)
class SetupRecord:
    item: str
    ref: str | None
    note: str
    done_at: datetime


class SetupLedger:
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    async def records(self, tenant_uuid: UUID) -> list[SetupRecord]:
        async with self._sessions() as s:
            rows = (
                await s.execute(
                    sa.select(
                        setup_table.c.item,
                        setup_table.c.ref,
                        setup_table.c.note,
                        setup_table.c.note_text,
                        setup_table.c.done_at,
                    )
                    .where(setup_table.c.tenant_uuid == tenant_uuid)
                    .order_by(setup_table.c.done_at)
                )
            ).all()
        return [
            SetupRecord(r.item, r.ref, load_text(r.note_text, r.note) or "", r.done_at)
            for r in rows
        ]

    async def record(
        self, tenant_uuid: UUID, outcome: SetupOutcome, operation: UUID | None
    ) -> None:
        async with self._sessions() as s:
            exists = await s.scalar(
                sa.select(setup_table.c.id).where(
                    setup_table.c.tenant_uuid == tenant_uuid, setup_table.c.item == outcome.item
                )
            )
            if exists is None:
                await s.execute(
                    setup_table.insert().values(
                        record_uuid=uuid7(),
                        tenant_uuid=tenant_uuid,
                        item=outcome.item,
                        ref=outcome.ref,
                        note=outcome.note[:_NOTE_MAX],
                        note_text=dump_text(outcome.note),
                        operation_uuid=operation,
                        done_at=datetime.now(UTC),
                    )
                )
                await s.commit()

    @staticmethod
    async def purge(session: AsyncSession, tenant_uuid: UUID) -> int:
        result = await session.execute(
            setup_table.delete().where(setup_table.c.tenant_uuid == tenant_uuid)
        )
        return affected(result)


class SetupRunner:
    def __init__(self, ledger: SetupLedger) -> None:
        self._ledger = ledger

    async def run(
        self,
        items: Sequence[SetupItem],
        ctx: SetupContext,
        switches: Mapping[str, bool],
    ) -> list[SetupOutcome]:
        known = {i.code for i in items}
        unknown = sorted(set(switches) - known)
        if unknown:
            logger.warning("初始化开关里有本系统没有的项，忽略：%s", ", ".join(unknown))
        out: list[SetupOutcome] = []
        done = {r.item: r for r in await self._ledger.records(ctx.tenant_uuid)}
        # 逐个：各项做的事不同；做完一项就记一笔，中途失败重试时从没做的那项接着
        for item in items:
            if not switches.get(item.code, item.default_on):
                continue
            record = done.get(item.code)
            if record is not None:
                out.append(SetupOutcome(item.code, SetupStatus.ALREADY, record.note))
                continue
            outcome = await item.run(ctx)
            if outcome.item != item.code:
                outcome = SetupOutcome(item.code, outcome.status, outcome.note, outcome.ref)
            if outcome.status is SetupStatus.DONE:
                await self._ledger.record(ctx.tenant_uuid, outcome, ctx.stamp.operation_uuid)
            logger.info(
                "租户 %s 的初始化项 %s：%s %s",
                ctx.tenant_uuid,
                item.code,
                outcome.status.value,
                outcome.note,
            )
            out.append(outcome)
        return out
