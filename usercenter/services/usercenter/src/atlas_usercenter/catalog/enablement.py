"""给租户开通、关闭应用；答「这个租户、这个人能不能用这个应用」（租户设计 §05、§10）。

★ 开通了本租户全员可用（没有按部门的范围）。内置应用不用开通。
★ 「仅系统租户」的应用（运营中心）只能开给系统租户。
"""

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
        """只查不改时用。"""
        return cls(session, Actor.system())

    # ───────────────────────────── 查

    async def enabled_apps(self) -> set[UUID]:
        """当前租户开通了的应用（内置应用没有开通记录，视为已开通，不在结果里）。"""
        return set(
            await self.session.scalars(
                select(TenantApp.app_uuid).where(TenantApp.status == Status.ACTIVE)
            )
        )

    async def tenants_of(self, app: App) -> list[Tenant]:
        """开通了这个应用的企业。"""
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
        """→ {应用: 开通了它的租户数}。只给运营接口：租户管理员不该知道别的租户用了什么。

        内置应用不需要开通（每个租户都能用），不在结果里。
        """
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
        """能用这些应用里的哪些：租户可用 ∧ 租户开通了该应用 ∧ 用户、应用未停用（租户设计 §10）。

        租户开通了就全员可用，数字员工也一样：它能干什么看直接授给它的权限（数字员工设计 §4）。
        include_disabled_apps：不看应用自己的启停（用户详情里要列出「停用了、但他有权用」的）。
        """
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
            # 「仅系统租户」的应用（运营中心）：别的租户就算有开通记录、建了同名角色，也不可访问
            and (tenant.is_system or not a.system_only)
            and (a.is_builtin or a.uuid in opened)
        }

    async def can_use(self, user: User, app: App) -> bool:
        return app.uuid in await self.accessible(user, [app])

    async def of_tenant(self, tenant_uuid: UUID) -> list[tuple[App, TenantApp | None]]:
        """全部非内置应用，以及该租户的开通情况。"""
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

    # ───────────────────────────── 开通、关闭

    async def find(self, app_uuid: UUID) -> App:
        """能开通的应用：不含内置的。"""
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
        """关闭只改状态：角色和授权留着，再开通就都回来。"""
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
