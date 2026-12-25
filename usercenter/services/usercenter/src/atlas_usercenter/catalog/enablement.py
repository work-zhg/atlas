from __future__ import annotations

from collections.abc import Sequence
from uuid import UUID

from atlas_base import utcnow
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..db.models import App, Tenant, TenantApp, User
from ..errors import Conflict, Forbidden, Invalid, NotFound
from ..kernel.audit import Actor, record
from ..kernel.tenancy import platform_scope, tenant_scope
from ..states import Status
from ..tenants.directory import get_tenant

__all__ = ["AppEnablement"]


class AppEnablement:
    def __init__(self, session: AsyncSession, actor: Actor) -> None:
        self.session = session
        self.actor = actor

    @classmethod
    def on(cls, session: AsyncSession) -> AppEnablement:
        return cls(session, Actor.system())

    async def enabled_apps(self) -> set[UUID]:
        return set(
            await self.session.scalars(
                select(TenantApp.app_uuid).where(TenantApp.status == Status.ACTIVE)
            )
        )

    async def tenants_of(self, app: App) -> list[Tenant]:
        with platform_scope(self.session):
            return list(
                await self.session.scalars(
                    select(Tenant)
                    .join(TenantApp, TenantApp.tenant_uuid == Tenant.uuid)
                    .where(TenantApp.app_uuid == app.uuid, TenantApp.status == Status.ACTIVE)
                    .order_by(Tenant.id)
                )
            )

    async def tenants_using(self) -> dict[UUID, int]:
        stmt = (
            select(TenantApp.app_uuid, func.count())
            .where(TenantApp.status == Status.ACTIVE)
            .group_by(TenantApp.app_uuid)
        )
        with platform_scope(self.session):
            return {a: int(n) for a, n in (await self.session.execute(stmt)).all()}

    async def require(self, app: App, tenant: Tenant) -> None:
        opened = (
            await self.session.execute(
                select(TenantApp).where(
                    TenantApp.app_uuid == app.uuid, TenantApp.tenant_uuid == tenant.uuid
                )
            )
        ).scalar_one_or_none()
        if opened is None or opened.status != Status.ACTIVE:
            raise Forbidden("APP_NOT_ENABLED", "该租户未开通此应用")

    async def accessible(
        self, user: User, apps: Sequence[App], *, include_disabled_apps: bool = False
    ) -> set[UUID]:
        if user.status == Status.DISABLED or not apps:
            return set()
        tenant = (
            await self.session.execute(select(Tenant).where(Tenant.uuid == user.tenant_uuid))
        ).scalar_one()
        if not tenant.usable():
            return set()
        opened = set(
            await self.session.scalars(
                select(TenantApp.app_uuid).where(
                    TenantApp.app_uuid.in_([a.uuid for a in apps]),
                    TenantApp.tenant_uuid == user.tenant_uuid,
                    TenantApp.status == Status.ACTIVE,
                )
            )
        )
        return {
            a.uuid
            for a in apps
            if (include_disabled_apps or a.status == Status.ACTIVE)
            and (tenant.is_system or not a.system_only)
            and (a.is_builtin or a.uuid in opened)
        }

    async def can_use(self, user: User, app: App) -> bool:
        return app.uuid in await self.accessible(user, [app])

    async def of_tenant(self, tenant_uuid: UUID) -> list[tuple[App, TenantApp | None]]:
        with platform_scope(self.session):
            await get_tenant(self.session, tenant_uuid)
        apps = list(
            await self.session.scalars(
                select(App).where(App.is_builtin.is_(False)).order_by(App.id)
            )
        )
        with tenant_scope(self.session, tenant_uuid):
            opened = {ta.app_uuid: ta for ta in await self.session.scalars(select(TenantApp))}
        return [(a, opened.get(a.uuid)) for a in apps]

    async def find(self, app_uuid: UUID) -> App:
        app = await self.session.scalar(select(App).where(App.uuid == app_uuid))
        if app is None or app.is_builtin:
            raise NotFound("APP_NOT_FOUND", "应用不存在")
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
            raise Invalid("APP_NOT_FOUND", f"应用 {'、'.join(missing)} 不存在", field="apps")
        return [found[c] for c in wanted]

    async def enable(self, t: Tenant, apps: Sequence[App]) -> None:
        if not t.is_system and (only := [a.name for a in apps if a.system_only]):
            raise Conflict("SYSTEM_ONLY_APP", f"{'、'.join(only)} 只能开给系统租户")
        await self._switch(t, apps, True)

    async def disable(self, t: Tenant, apps: Sequence[App]) -> None:
        await self._switch(t, apps, False)

    async def _switch(self, t: Tenant, apps: Sequence[App], enabled: bool) -> None:
        ids = [a.uuid for a in apps]
        with tenant_scope(self.session, t.uuid):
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
                elif enabled:
                    self.session.add(TenantApp(app_uuid=app_uuid, enabled_at=utcnow()))
            await self.session.flush()
        for app in apps:
            record(
                self.session,
                self.actor,
                "tenant.app_enable" if enabled else "tenant.app_disable",
                "tenant",
                t.uuid,
                f"{t.name} · {app.name}",
            )
        await self.session.flush()
