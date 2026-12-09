"""新租户初始化（c4-model/opscenter/design-tenant-setup.html）：初始化项的写法和执行。

宿主把「新企业在我这里要准备的东西」写成几个初始化项（SetupItem），挂在 TenantLifecycle.setup_items
上。创建租户时本库在 create 之后按运营中心带来的开关逐项执行：

    开关关着            不做（结果里也不出现）；没带开关的按这一项的 default_on
    初始化记录里有      回「做过」（ALREADY），不再做
    run 回「做了」      记进初始化记录（app_tenant_setup）
    run 回「跳过」      前提不满足（比如没有可用的模型），附原因；不记，以后补做还能再试
    run 抛错            暂时性的问题（依赖的服务连不上）：整个创建失败，运营中心退避重试；
                       前面做了的已经记下，重做时回「做过」

★ 每一项都必须能重做：做到一半再来一次，补完没做完的，不建出第二份（靠「按固定标识找已有的」，
  不靠幂等键）。
★ 结果只带项目编码、状态和一句话，不带企业的数据：运营中心看不到企业里的内容。
"""

from __future__ import annotations

import logging
from abc import ABC, abstractmethod
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any, ClassVar
from uuid import UUID

import sqlalchemy as sa
from atlas_appconfig.db import uuid7
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from .db import setup_table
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


class SetupStatus(StrEnum):
    DONE = "DONE"
    SKIPPED = "SKIPPED"
    ALREADY = "ALREADY"


@dataclass(frozen=True)
class SetupOutcome:
    """一项的结果。

    note：给运营人员看的一句话（做了什么 / 为什么跳过）；ref：做出了什么（只进初始化记录）。
    """

    item: str
    status: SetupStatus
    note: str = ""
    ref: str | None = None

    @classmethod
    def done(cls, item: str, note: str = "", *, ref: str | None = None) -> SetupOutcome:
        return cls(item, SetupStatus.DONE, note[:500], ref)

    @classmethod
    def skipped(cls, item: str, reason: str) -> SetupOutcome:
        return cls(item, SetupStatus.SKIPPED, reason[:500])

    def view(self) -> dict[str, Any]:
        return {"item": self.item, "status": self.status.value, "note": self.note}


@dataclass(frozen=True)
class TenantBasics:
    """企业基本信息：来自用户中心建企业那一步（补做时运营中心现问用户中心）。根部门这类组织信息不在
    这里：要用的系统自己问用户中心。"""

    admin_uuid: UUID | None = None
    admin_account: str | None = None
    apps: tuple[str, ...] = ()

    @classmethod
    def parse(cls, raw: Any) -> TenantBasics:
        if raw is None:
            return cls()
        if not isinstance(raw, Mapping):
            raise ValueError("basics 必须是 JSON 对象")
        admin = raw.get("admin_uuid")
        apps = raw.get("apps") or []
        if not isinstance(apps, list) or not all(isinstance(a, str) for a in apps):
            raise ValueError("basics.apps 必须是字符串列表")
        account = raw.get("admin_account")
        return cls(
            admin_uuid=UUID(str(admin)) if admin else None,
            admin_account=str(account) if account else None,
            apps=tuple(apps),
        )


@dataclass(frozen=True)
class SetupContext:
    """初始化项执行时知道的东西。在这个租户的上下文里执行（TenantScope 已经进入）。"""

    tenant_uuid: UUID
    basics: TenantBasics = field(default_factory=TenantBasics)
    stamp: OperatorStamp = field(default_factory=OperatorStamp)

    @property
    def admin_uuid(self) -> UUID | None:
        return self.basics.admin_uuid


class SetupItem(ABC):
    """一个初始化项。宿主继承它：给出编码（系统内唯一）、名字、一句话说明、默认开不开，写 run。

    run 前提不满足要返回 SetupOutcome.skipped(...)，不要抛错；只有暂时性的问题才抛
    （让运营中心重试）。
    参数不合法这类重做也没用的，抛 Rejected。
    """

    code: ClassVar[str]
    name: ClassVar[str]
    description: ClassVar[str] = ""
    default_on: ClassVar[bool] = True

    @abstractmethod
    async def run(self, ctx: SetupContext) -> SetupOutcome: ...

    def view(self) -> dict[str, Any]:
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
    """初始化记录：只记做了的。

    按 tenant_uuid 显式过滤（不是宿主的 ORM 表，不走自动租户过滤）。
    """

    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    async def done(self, tenant_uuid: UUID, item: str) -> SetupRecord | None:
        async with self._sessions() as s:
            row = (
                await s.execute(
                    sa.select(
                        setup_table.c.item,
                        setup_table.c.ref,
                        setup_table.c.note,
                        setup_table.c.done_at,
                    ).where(setup_table.c.tenant_uuid == tenant_uuid, setup_table.c.item == item)
                )
            ).first()
        return SetupRecord(row.item, row.ref, row.note, row.done_at) if row else None

    async def records(self, tenant_uuid: UUID) -> list[SetupRecord]:
        async with self._sessions() as s:
            rows = (
                await s.execute(
                    sa.select(
                        setup_table.c.item,
                        setup_table.c.ref,
                        setup_table.c.note,
                        setup_table.c.done_at,
                    )
                    .where(setup_table.c.tenant_uuid == tenant_uuid)
                    .order_by(setup_table.c.done_at)
                )
            ).all()
        return [SetupRecord(r.item, r.ref, r.note, r.done_at) for r in rows]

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
                        note=outcome.note,
                        operation_uuid=operation,
                        done_at=datetime.now(UTC),
                    )
                )
                await s.commit()

    @staticmethod
    async def purge(session: AsyncSession, tenant_uuid: UUID) -> int:
        """关闭租户时删掉这个租户的全部记录（调用方在 OPS 系统范围里、负责提交）。"""
        result = await session.execute(
            setup_table.delete().where(setup_table.c.tenant_uuid == tenant_uuid)
        )
        return int(result.rowcount or 0)  # type: ignore[attr-defined]


class SetupRunner:
    """按开关逐项执行初始化项。"""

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
            # 运营中心按汇总校验过；这里不认识（比如这一项刚下线）就忽略，不让开通卡住
            logger.warning("初始化开关里有本系统没有的项，忽略：%s", ", ".join(unknown))
        out: list[SetupOutcome] = []
        for item in items:
            if not switches.get(item.code, item.default_on):
                continue
            record = await self._ledger.done(ctx.tenant_uuid, item.code)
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
