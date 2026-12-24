"""运营审计（c4-model/opscenter/code-access.html · AuditLog）：只追加，不改不删。

★ 写接口在接口层统一记一条「发起」；跨系统的操作结果要等很久，由租户领域在操作结束时补记。
★ detail 只放参数摘要：密码、临时密码、密钥一律不进审计（调用方传进来之前就要去掉）。
★ 有哪些动作、叫什么、归哪一类都登记在这里（ACTIONS）：没登记的记不进去，审计页照着显示。
"""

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
    #: 跨系统的操作还在做，做完后补记
    RUNNING = "RUNNING"


@dataclass(frozen=True)
class Action:
    label: str
    category: Category
    #: 没写结果时算什么：一般记下时就已经成了；跨系统的操作是还在做
    unsettled: Outcome = Outcome.OK


#: 编码 → 动作。编码入库，不能改；system.<方法> 是经代理改业务系统，名字前面再加系统名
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
    # 运营中心还有自己的账号时留下的记录，不再新增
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


#: 永远不进审计的字段名（不管嵌在哪一层）
_SECRET_KEYS = {"password", "old_password", "new_password", "temp_password", "app_secret", "secret"}


@dataclass(frozen=True)
class Who:
    """做这件事的运营人员（用户中心里系统租户的人）；后台任务自动发起时 uuid 为空。"""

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
    #: 模块的数据编码
    module: str | None = None
    tenant_uuid: UUID | None = None
    operator_uuid: UUID | None = None
    before: datetime | None = None
    limit: int = 50


class AuditRepository:
    """ops_audit 只追加：插入、补记结果、按条件查；没有删除。"""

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
        """从新到旧，一次最多 200 条。"""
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
    """运营审计的入口：记「发起」、补记结果、查。"""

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
            # 显式给：调用方 flush 之前就要引用它（租户操作记下「发起」那条审计）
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
