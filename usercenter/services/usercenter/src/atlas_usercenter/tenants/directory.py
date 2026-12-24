"""租户领域（c4-model/usercenter/code-tenants.html）：查企业、改企业、停用和恢复。

★ 不依赖任何别的领域：别的领域都要问「这个企业能不能用」。建企业、删企业要碰几乎所有领域，
  在租户开通（provisioning/）。列表里的人数由入口向人员与组织问，再拼上。
★ 都在跨租户范围里执行，只碰 uc_tenant。
"""

from __future__ import annotations

import re
from collections.abc import Callable, Sequence
from datetime import datetime, timedelta
from enum import StrEnum
from typing import Any, TypedDict
from uuid import UUID

from atlas_base import utcnow
from sqlalchemy import ColumnElement, and_, func, or_, select, true
from sqlalchemy.ext.asyncio import AsyncSession

from ..common import require_text
from ..db.models import Tenant
from ..errors import Invalid, NotFound
from ..kernel.audit import Actor, record
from ..kernel.tenancy import platform_scope
from ..states import TenantStatus

__all__ = [
    "TENANT_CODE_RE",
    "TenantDirectory",
    "TenantState",
    "check_code",
    "check_quota",
    "find_by_code",
    "get_tenant",
    "sole_tenant",
]


TENANT_CODE_RE = re.compile(r"^[a-z][a-z0-9-]{1,31}$")


class TenantState(StrEnum):
    """租户列表的筛选。正常 = 可用；到期 = 启用着、30 天内到期或已经过期。"""

    ALL = "all"
    ACTIVE = "active"
    EXPIRING = "expiring"
    SUSPENDED = "suspended"
    CLOSED = "closed"


class TenantCounts(TypedDict):
    """每种筛选有几个租户，见 TenantState。"""

    all: int
    active: int
    expiring: int
    suspended: int
    closed: int


_EXPIRING_WITHIN = timedelta(days=30)


#: 每种状态的条件（传入现在的时间）
_IN_STATE: dict[TenantState, Callable[[datetime], ColumnElement[bool]]] = {
    TenantState.ALL: lambda now: true(),
    TenantState.ACTIVE: lambda now: and_(
        Tenant.status == TenantStatus.ACTIVE,
        or_(Tenant.expires_at.is_(None), Tenant.expires_at > now),
    ),
    TenantState.EXPIRING: lambda now: and_(
        Tenant.status == TenantStatus.ACTIVE, Tenant.expires_at <= now + _EXPIRING_WITHIN
    ),
    TenantState.SUSPENDED: lambda now: Tenant.status == TenantStatus.SUSPENDED,
    TenantState.CLOSED: lambda now: Tenant.status == TenantStatus.CLOSED,
}


async def get_tenant(session: AsyncSession, uuid: UUID) -> Tenant:
    t = (await session.execute(select(Tenant).where(Tenant.uuid == uuid))).scalar_one_or_none()
    if t is None:
        raise NotFound("TENANT_NOT_FOUND", "租户不存在")
    return t


async def find_by_code(session: AsyncSession, code: str | None) -> Tenant | None:
    code = (code or "").strip().lower()
    if not code:
        return None
    return (await session.execute(select(Tenant).where(Tenant.code == code))).scalar_one_or_none()


async def sole_tenant(session: AsyncSession) -> Tenant | None:
    """只有一个租户时返回它 —— 单租户部署登录不用填企业代码。"""
    rows = list(await session.scalars(select(Tenant).limit(2)))
    return rows[0] if len(rows) == 1 else None


def check_code(code: str) -> str:
    if not TENANT_CODE_RE.match(code):
        raise Invalid(
            "VALIDATION_FAILED",
            "企业代码：小写字母开头，小写字母、数字与 -，2–32 位",
            field="code",
        )
    return code


def check_quota(value: Any) -> int | None:
    if value in (None, ""):
        return None
    try:
        n = int(value)
    except (TypeError, ValueError) as exc:
        raise Invalid("VALIDATION_FAILED", "人员配额必须是正整数", field="max_users") from exc
    if n <= 0:
        raise Invalid("VALIDATION_FAILED", "人员配额必须是正整数", field="max_users")
    return n


class TenantDirectory:
    """运营中心经运营接口调用（api/ops.py）。"""

    def __init__(self, session: AsyncSession, actor: Actor) -> None:
        self.session = session
        self.actor = actor

    async def get(self, uuid: UUID) -> Tenant:
        with platform_scope(self.session):
            return await get_tenant(self.session, uuid)

    async def all(self) -> list[Tenant]:
        """全部：给后台整批处理（补建、同步应用目录）；页面用 search。"""
        with platform_scope(self.session):
            return list(await self.session.scalars(select(Tenant).order_by(Tenant.id)))

    async def search(
        self,
        *,
        q: str = "",
        state: TenantState = TenantState.ALL,
        ids: Sequence[UUID] | None = None,
        limit: int,
        offset: int = 0,
    ) -> tuple[list[Tenant], int, TenantCounts]:
        """一页租户（名称、企业代码里找）→ (租户, 总数, 各状态的个数)。

        各状态的个数是全部租户的，不随搜索词变：页面上几个筛选按钮后面的数字。
        """
        now = utcnow()
        where = [_IN_STATE[state](now)]
        if q := q.strip():
            where.append(
                Tenant.name.icontains(q, autoescape=True)
                | Tenant.code.icontains(q, autoescape=True)
            )
        if ids is not None:
            where.append(Tenant.uuid.in_(ids))
        with platform_scope(self.session):
            totals = (
                await self.session.execute(
                    select(
                        func.count().filter(*where),
                        *(func.count().filter(_IN_STATE[s](now)) for s in TenantState),
                    ).select_from(Tenant)
                )
            ).one()
            rows = list(
                await self.session.scalars(
                    select(Tenant).where(*where).order_by(Tenant.id).limit(limit).offset(offset)
                )
            )
        found = {s: int(n) for s, n in zip(TenantState, totals[1:], strict=True)}
        counts: TenantCounts = {
            "all": found[TenantState.ALL],
            "active": found[TenantState.ACTIVE],
            "expiring": found[TenantState.EXPIRING],
            "suspended": found[TenantState.SUSPENDED],
            "closed": found[TenantState.CLOSED],
        }
        return rows, int(totals[0]), counts

    async def expired(self) -> list[Tenant]:
        """已过到期时间、但还没停用的租户：运营中心据此发起停用（到期走停用流程）。"""
        with platform_scope(self.session):
            return list(
                await self.session.scalars(
                    select(Tenant)
                    .where(Tenant.status == TenantStatus.ACTIVE, Tenant.expires_at <= utcnow())
                    .order_by(Tenant.expires_at)
                )
            )

    async def update(self, uuid: UUID, data: dict[str, Any]) -> Tenant:
        """改名字、人员名额、到期时间。状态不在这里改：停用 / 恢复见 block、unblock。"""
        t = await self.get(uuid)
        changes: dict[str, Any] = {}
        if "name" in data:
            name = require_text(data["name"], "name", "租户名称", 64)
            if name != t.name:
                changes["name"] = [t.name, name]
                t.name = name
        if "max_users" in data:
            t.max_users = check_quota(data["max_users"])
            changes["max_users"] = t.max_users
        if "expires_at" in data:
            if data["expires_at"] is not None:
                t.assert_not_system("设到期时间")
            t.expires_at = data["expires_at"]
            changes["expires_at"] = t.expires_at.isoformat() if t.expires_at else None
        if changes:
            t.version += 1
            record(
                self.session, self.actor, "tenant.update", "tenant", t.uuid, t.name, changes=changes
            )
        await self.session.flush()
        return t

    async def block(self, uuid: UUID) -> Tenant:
        """挡住这个租户的入口：登录、网关校验、各系统调开放接口都看它。幂等。

        ★ 只挡新请求。在跑的后台工作由运营中心随后通知各系统挂起（租户隔离设计 §10）。
        """
        t = await self.get(uuid)
        t.assert_not_system("停用")
        return await self._set_status(t, TenantStatus.SUSPENDED, "tenant.block")

    async def unblock(self, uuid: UUID) -> Tenant:
        return await self._set_status(await self.get(uuid), TenantStatus.ACTIVE, "tenant.unblock")

    async def _set_status(self, t: Tenant, status: TenantStatus, action: str) -> Tenant:
        if t.status != status:
            record(
                self.session,
                self.actor,
                action,
                "tenant",
                t.uuid,
                t.name,
                changes={"status": [t.status, status]},
            )
            t.status = status
            t.version += 1
        await self.session.flush()
        return t
