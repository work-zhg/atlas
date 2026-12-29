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
from ..errors import Conflict, Invalid, NotFound
from ..i18n import t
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
    tenant = (await session.execute(select(Tenant).where(Tenant.uuid == uuid))).scalar_one_or_none()
    if tenant is None:
        raise NotFound("TENANT_NOT_FOUND", t("tenant.notFound"))
    return tenant


async def find_by_code(session: AsyncSession, code: str | None) -> Tenant | None:
    code = (code or "").strip().lower()
    if not code:
        return None
    return (await session.execute(select(Tenant).where(Tenant.code == code))).scalar_one_or_none()


async def sole_tenant(session: AsyncSession) -> Tenant | None:
    rows = list(
        await session.scalars(select(Tenant).where(Tenant.status != TenantStatus.CLOSED).limit(2))
    )
    return rows[0] if len(rows) == 1 else None


def check_code(code: str) -> str:
    if not TENANT_CODE_RE.match(code):
        raise Invalid(
            "VALIDATION_FAILED",
            t("tenant.codeFormat"),
            field="code",
        )
    return code


def check_quota(value: Any) -> int | None:
    if value in (None, ""):
        return None
    try:
        n = int(value)
    except (TypeError, ValueError) as exc:
        raise Invalid("VALIDATION_FAILED", t("tenant.limitFormat"), field="max_users") from exc
    if n <= 0:
        raise Invalid("VALIDATION_FAILED", t("tenant.limitFormat"), field="max_users")
    return n


class TenantDirectory:
    def __init__(self, session: AsyncSession, actor: Actor) -> None:
        self.session = session
        self.actor = actor

    async def get(self, uuid: UUID) -> Tenant:
        with platform_scope(self.session):
            return await get_tenant(self.session, uuid)

    async def editable(self, uuid: UUID) -> Tenant:
        tenant = await self.get(uuid)
        if tenant.status == TenantStatus.CLOSED:
            raise Conflict("TENANT_CLOSED", t("tenant.closed"))
        return tenant

    async def all(self) -> list[Tenant]:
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
        with platform_scope(self.session):
            return list(
                await self.session.scalars(
                    select(Tenant)
                    .where(Tenant.status == TenantStatus.ACTIVE, Tenant.expires_at <= utcnow())
                    .order_by(Tenant.expires_at)
                )
            )

    async def update(self, uuid: UUID, data: dict[str, Any]) -> Tenant:
        tenant = await self.editable(uuid)
        changes: dict[str, Any] = {}
        if "name" in data:
            name = require_text(data["name"], "name", t("tenant.name"), 64)
            if name != tenant.name:
                changes["name"] = [tenant.name, name]
                tenant.name = name
        if "max_users" in data:
            tenant.max_users = check_quota(data["max_users"])
            changes["max_users"] = tenant.max_users
        if "expires_at" in data:
            if data["expires_at"] is not None:
                tenant.assert_not_system(t("tenant.actionSetExpiry"))
            tenant.expires_at = data["expires_at"]
            changes["expires_at"] = tenant.expires_at.isoformat() if tenant.expires_at else None
        if changes:
            tenant.version += 1
            record(
                self.session,
                self.actor,
                "tenant.update",
                "tenant",
                tenant.uuid,
                tenant.name,
                changes=changes,
            )
        await self.session.flush()
        return tenant

    async def block(self, uuid: UUID) -> Tenant:
        tenant = await self.editable(uuid)
        tenant.assert_not_system(t("app.actionDisable"))
        return await self._set_status(tenant, TenantStatus.SUSPENDED, "tenant.block")

    async def unblock(self, uuid: UUID) -> Tenant:
        tenant = await self.editable(uuid)
        return await self._set_status(tenant, TenantStatus.ACTIVE, "tenant.unblock")

    async def _set_status(self, tenant: Tenant, status: TenantStatus, action: str) -> Tenant:
        if tenant.status != status:
            record(
                self.session,
                self.actor,
                action,
                "tenant",
                tenant.uuid,
                tenant.name,
                changes={"status": [tenant.status, status]},
            )
            tenant.status = status
            tenant.version += 1
        await self.session.flush()
        return tenant
