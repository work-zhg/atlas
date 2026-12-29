from __future__ import annotations

from collections.abc import Sequence
from uuid import UUID

from sqlalchemy import ColumnElement, and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..db.models import App, Tenant, TenantApp, User
from ..errors import Conflict, Forbidden, Invalid, NotFound
from ..i18n import t
from ..kernel.audit import Actor, record
from ..kernel.tenancy import platform_scope, tenant_scope
from ..states import Status, TenantStatus
from ..tenants.directory import get_tenant

__all__ = ["AppEnablement", "tenant_can_use"]


def tenant_can_use(app: App) -> ColumnElement[bool]:
    blocked = select(TenantApp.tenant_uuid).where(
        TenantApp.app_uuid == app.uuid, TenantApp.status == Status.DISABLED
    )
    usable = and_(Tenant.status != TenantStatus.CLOSED, Tenant.uuid.not_in(blocked))
    return and_(usable, Tenant.is_system.is_(True)) if app.system_only else usable


class AppEnablement:
    def __init__(self, session: AsyncSession, actor: Actor) -> None:
        self.session = session
        self.actor = actor

    @classmethod
    def on(cls, session: AsyncSession) -> AppEnablement:
        return cls(session, Actor.system())

    async def usable(self, tenant: Tenant, apps: Sequence[App]) -> set[UUID]:
        if not apps:
            return set()
        blocked = set(
            await self.session.scalars(
                select(TenantApp.app_uuid).where(
                    TenantApp.tenant_uuid == tenant.uuid, TenantApp.status == Status.DISABLED
                )
            )
        )
        return {
            a.uuid
            for a in apps
            if a.is_builtin or (a.uuid not in blocked and (tenant.is_system or not a.system_only))
        }

    async def tenants_of(self, app: App) -> list[Tenant]:
        with platform_scope(self.session):
            return list(
                await self.session.scalars(
                    select(Tenant).where(tenant_can_use(app)).order_by(Tenant.id)
                )
            )

    async def tenants_using(self, apps: Sequence[App]) -> dict[UUID, int]:
        with platform_scope(self.session):
            tenants = await self.session.execute(
                select(Tenant.is_system, func.count())
                .where(Tenant.status != TenantStatus.CLOSED)
                .group_by(Tenant.is_system)
            )
            blocked = await self.session.execute(
                select(TenantApp.app_uuid, Tenant.is_system, func.count())
                .join(Tenant, Tenant.uuid == TenantApp.tenant_uuid)
                .where(TenantApp.status == Status.DISABLED, Tenant.status != TenantStatus.CLOSED)
                .group_by(TenantApp.app_uuid, Tenant.is_system)
            )
        total = {bool(is_system): int(n) for is_system, n in tenants}
        minus = {(app_uuid, bool(is_system)): int(n) for app_uuid, is_system, n in blocked}
        return {
            a.uuid: sum(
                n - minus.get((a.uuid, is_system), 0)
                for is_system, n in total.items()
                if is_system or not a.system_only
            )
            for a in apps
        }

    async def require(self, app: App, tenant: Tenant) -> None:
        if app.uuid not in await self.usable(tenant, [app]):
            raise Forbidden("APP_NOT_ENABLED", t("app.notEnabled"))

    async def accessible(self, user: User, apps: Sequence[App]) -> set[UUID]:
        if user.status == Status.DISABLED or not apps:
            return set()
        tenant = (
            await self.session.execute(select(Tenant).where(Tenant.uuid == user.tenant_uuid))
        ).scalar_one()
        if not tenant.usable():
            return set()
        return await self.usable(tenant, [a for a in apps if a.status == Status.ACTIVE])

    async def can_use(self, user: User, app: App) -> bool:
        return app.uuid in await self.accessible(user, [app])

    async def of_tenant(self, tenant_uuid: UUID) -> list[tuple[App, bool]]:
        with platform_scope(self.session):
            tenant = await get_tenant(self.session, tenant_uuid)
        apps = [
            a
            for a in await self.session.scalars(
                select(App).where(App.is_builtin.is_(False)).order_by(App.id)
            )
            if tenant.is_system or not a.system_only
        ]
        with tenant_scope(self.session, tenant_uuid):
            usable = await self.usable(tenant, apps)
        return [(a, a.uuid in usable) for a in apps]

    async def find(self, app_uuid: UUID) -> App:
        app = await self.session.scalar(select(App).where(App.uuid == app_uuid))
        if app is None or app.is_builtin:
            raise NotFound("APP_NOT_FOUND", t("app.notFound"))
        return app

    async def find_by_codes(self, codes: Sequence[str]) -> list[App]:
        wanted = list(dict.fromkeys(c.strip() for c in codes if c and c.strip()))
        if not wanted:
            return []
        found = {
            a.code: a
            for a in await self.session.scalars(
                select(App).where(App.code.in_(wanted), App.is_builtin.is_(False))
            )
        }
        if missing := [c for c in wanted if c not in found]:
            raise Invalid(
                "APP_NOT_FOUND",
                t("app.missing", missing=list(missing)),
                field="blocked_apps",
            )
        return [found[c] for c in wanted]

    async def enable(self, tenant: Tenant, apps: Sequence[App]) -> None:
        if not tenant.is_system and (only := [a.name for a in apps if a.system_only]):
            raise Conflict("SYSTEM_ONLY_APP", t("app.systemOnly", only=list(only)))
        await self._switch(tenant, apps, True)

    async def disable(self, tenant: Tenant, apps: Sequence[App]) -> None:
        await self._switch(tenant, apps, False)

    async def _switch(self, tenant: Tenant, apps: Sequence[App], enabled: bool) -> None:
        if not apps:
            return
        ids = [a.uuid for a in apps]
        with tenant_scope(self.session, tenant.uuid):
            rows = {
                r.app_uuid: r
                for r in await self.session.scalars(
                    select(TenantApp).where(TenantApp.app_uuid.in_(ids))
                )
            }
            for app_uuid in ids:
                row = rows.get(app_uuid)
                if row is not None:
                    row.status = Status.ACTIVE if enabled else Status.DISABLED
                elif not enabled:
                    self.session.add(TenantApp(app_uuid=app_uuid, status=Status.DISABLED))
            await self.session.flush()
        for app in apps:
            record(
                self.session,
                self.actor,
                "tenant.app_enable" if enabled else "tenant.app_disable",
                "tenant",
                tenant.uuid,
                f"{tenant.name} · {app.name}",
            )
        await self.session.flush()
