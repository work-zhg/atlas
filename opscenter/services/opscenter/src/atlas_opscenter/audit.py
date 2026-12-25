from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Any
from uuid import UUID, uuid4

from atlas_base import utcnow
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from .db.models import AuditEntry

__all__ = [
    "ACTIONS",
    "Action",
    "AuditFilter",
    "AuditLog",
    "AuditRepository",
    "Category",
    "Outcome",
    "Who",
    "outcome_of",
]


class Category(StrEnum):
    """审计页按它筛。label 是显示的名字。"""

    TENANT = "tenant"
    SIGNUP = "signup"
    SYSTEM = "system"
    ACCOUNT = "account"

    @property
    def label(self) -> str:
        return _CATEGORY_LABELS[self]


_CATEGORY_LABELS = {
    Category.TENANT: "租户",
    Category.SIGNUP: "自助注册",
    Category.SYSTEM: "系统与应用目录",
    Category.ACCOUNT: "运营账号（以前的）",
}


class Outcome(StrEnum):
    OK = "OK"
    FAILED = "FAILED"
    RUNNING = "RUNNING"


@dataclass(frozen=True)
class Action:
    label: str
    category: Category
    unsettled: Outcome = Outcome.OK


ACTIONS: Mapping[str, Action] = {
    "tenant.open": Action("开通租户", Category.TENANT, Outcome.RUNNING),
    "tenant.suspend": Action("停用租户", Category.TENANT, Outcome.RUNNING),
    "tenant.resume": Action("恢复租户", Category.TENANT, Outcome.RUNNING),
    "tenant.close": Action("关闭租户", Category.TENANT, Outcome.RUNNING),
    "tenant.setup": Action("做初始化", Category.TENANT, Outcome.RUNNING),
    "tenant.backfill": Action("给新接入的系统补建", Category.TENANT, Outcome.RUNNING),
    "tenant.update": Action("修改租户", Category.TENANT),
    "tenant.retry": Action("立即重做失败的步骤", Category.TENANT),
    "tenant.reissue_admin_password": Action("补发首个管理员的临时密码", Category.TENANT),
    "signup.settings": Action("修改自助注册设置", Category.SIGNUP),
    "system.post": Action("提交", Category.SYSTEM),
    "system.put": Action("修改", Category.SYSTEM),
    "system.patch": Action("修改", Category.SYSTEM),
    "system.delete": Action("删除", Category.SYSTEM),
    "login.ok": Action("登录", Category.ACCOUNT),
    "login.failed": Action("登录失败", Category.ACCOUNT, Outcome.FAILED),
    "login.locked": Action("登录失败，账号已锁定", Category.ACCOUNT, Outcome.FAILED),
    "operator.create": Action("开运营账号", Category.ACCOUNT),
    "operator.update": Action("修改运营账号", Category.ACCOUNT),
    "operator.enable": Action("启用运营账号", Category.ACCOUNT),
    "operator.disable": Action("停用运营账号", Category.ACCOUNT),
    "operator.reset_password": Action("重置运营账号的密码", Category.ACCOUNT),
    "operator.change_password": Action("修改自己的密码", Category.ACCOUNT),
}


def outcome_of(entry: AuditEntry) -> Outcome:
    if entry.result:
        return Outcome(entry.result)
    known = ACTIONS.get(entry.action)
    return known.unsettled if known else Outcome.OK


_SECRET_KEYS = {"password", "old_password", "new_password", "temp_password", "app_secret", "secret"}


@dataclass(frozen=True)
class Who:
    operator_uuid: UUID | None = None
    name: str | None = None

    @classmethod
    def system(cls) -> Who:
        return cls(None, "运营中心")


def _clean(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: _clean(v) for k, v in value.items() if k not in _SECRET_KEYS}
    if isinstance(value, list):
        return [_clean(v) for v in value]
    if isinstance(value, UUID):
        return str(value)
    if isinstance(value, datetime):
        return value.isoformat()
    return value


@dataclass(frozen=True)
class AuditFilter:
    category: Category | None = None
    module: str | None = None
    tenant_uuid: UUID | None = None
    operator_uuid: UUID | None = None
    before: datetime | None = None
    limit: int = 50


class AuditRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    def append(self, entry: AuditEntry) -> AuditEntry:
        self._session.add(entry)
        return entry

    async def complete(self, audit_uuid: UUID, result: str) -> None:
        await self._session.execute(
            update(AuditEntry)
            .where(AuditEntry.audit_uuid == audit_uuid)
            .values(result=result, finished_at=utcnow())
        )

    async def search(self, f: AuditFilter) -> list[AuditEntry]:
        stmt = select(AuditEntry).order_by(AuditEntry.at.desc(), AuditEntry.id.desc())
        if f.category:
            codes = [code for code, a in ACTIONS.items() if a.category is f.category]
            stmt = stmt.where(AuditEntry.action.in_(codes))
        if f.module:
            stmt = stmt.where(AuditEntry.module == f.module)
        if f.tenant_uuid:
            stmt = stmt.where(AuditEntry.tenant_uuid == f.tenant_uuid)
        if f.operator_uuid:
            stmt = stmt.where(AuditEntry.operator_uuid == f.operator_uuid)
        if f.before:
            stmt = stmt.where(AuditEntry.at < f.before)
        return list(await self._session.scalars(stmt.limit(max(1, min(f.limit, 200)))))


class AuditLog:
    @staticmethod
    def record(
        session: AsyncSession,
        who: Who,
        action: str,
        *,
        module: str | None = None,
        target: str | None = None,
        tenant_uuid: UUID | None = None,
        detail: dict[str, Any] | None = None,
        result: str | None = None,
    ) -> AuditEntry:
        if action not in ACTIONS:
            raise ValueError(f"审计动作 {action} 没有登记：在 audit.ACTIONS 里写上名字和分类")
        entry = AuditEntry(
            audit_uuid=uuid4(),
            operator_uuid=who.operator_uuid,
            operator_name=(who.name or "")[:32] or None,
            action=action,
            module=module,
            target=(target or "")[:200] or None,
            tenant_uuid=tenant_uuid,
            detail=_clean(detail) if detail else None,
            result=result,
            finished_at=utcnow() if result else None,
        )
        return AuditRepository(session).append(entry)

    @staticmethod
    async def complete(session: AsyncSession, audit_uuid: UUID, result: str) -> None:
        await AuditRepository(session).complete(audit_uuid, result)

    @staticmethod
    async def search(session: AsyncSession, f: AuditFilter) -> list[AuditEntry]:
        return await AuditRepository(session).search(f)
