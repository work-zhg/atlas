from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from ..catalog.enablement import AppEnablement
from ..catalog.sync import sync_builtin
from ..common import require_text, violated
from ..db.models import App, Tenant, User
from ..errors import Conflict, NotFound
from ..i18n import t
from ..kernel.audit import Actor, record
from ..kernel.tenancy import platform_scope
from ..settings import UCSettings
from ..states import TenantStatus
from ..tenants.directory import TenantDirectory, check_code, check_quota, find_by_code
from .first_admin import FirstAdmin
from .purge import PURGES
from .spec import AdminSpec, TenantSpec

__all__ = ["Opened", "SystemMoved", "TenantProvisioning"]

FIRST_TENANT_CODE = "default"


def _retired(code: str, seq: int) -> str:
    mark = f"~{seq}"
    return code[: 32 - len(mark)] + mark


@dataclass(frozen=True)
class Opened:
    tenant: Tenant
    admin: User
    temp_password: str | None
    created: bool


@dataclass(frozen=True)
class SystemMoved:
    tenant: Tenant
    previous: Tenant | None
    apps: list[App]


class TenantProvisioning:
    def __init__(self, session: AsyncSession, actor: Actor, settings: UCSettings) -> None:
        self.session = session
        self.actor = actor
        self.tenants = TenantDirectory(session, actor)
        self.apps = AppEnablement(session, actor)
        self.first_admin = FirstAdmin(session, actor, settings)

    async def open(self, spec: TenantSpec) -> Opened:
        code = (spec.code or "").strip().lower()
        with platform_scope(self.session):
            existing = await self.session.scalar(select(Tenant).where(Tenant.uuid == spec.uuid))
        if existing is not None:
            return await self._reopen(existing, code, spec)
        check_code(code)
        with platform_scope(self.session):
            if await find_by_code(self.session, code):
                raise Conflict("TENANT_CODE_EXISTS", t("tenant.codeExists"))
        tenant = Tenant(
            uuid=spec.uuid,
            code=code,
            name=require_text(spec.name, "name", t("tenant.name"), 64),
            status=TenantStatus.ACTIVE,
            max_users=check_quota(spec.max_users),
            expires_at=spec.expires_at,
        )
        self.session.add(tenant)
        try:
            await self.session.flush()
        except IntegrityError as exc:
            if violated(exc, "uc_tenant_code"):
                raise Conflict("TENANT_CODE_EXISTS", t("tenant.codeExists")) from exc
            raise
        record(
            self.session, self.actor, "tenant.create", "tenant", tenant.uuid, tenant.name, code=code
        )
        admin, temp = await self.first_admin.create(
            tenant, spec.admin, root_name=tenant.name, tenant_created=True
        )
        await self._set_up_apps(tenant, spec)
        return Opened(tenant, admin, temp, True)

    async def _reopen(self, tenant: Tenant, code: str, spec: TenantSpec) -> Opened:
        if tenant.code != code:
            raise Conflict("TENANT_UUID_CONFLICT", t("tenant.uuidTaken"))
        if tenant.status == TenantStatus.CLOSED:
            raise Conflict("TENANT_CLOSED", t("tenant.closed"))
        await self._set_up_apps(tenant, spec)
        admin = await self.first_admin.of(tenant)
        if spec.admin.password or self.first_admin.activated(admin):
            return Opened(tenant, admin, None, False)
        return Opened(tenant, admin, await self.first_admin.reissue(tenant, admin), False)

    async def open_first(self, company: str, admin: AdminSpec) -> Opened:
        with platform_scope(self.session):
            if await self.session.scalar(select(func.count()).select_from(User)):
                raise Conflict("ALREADY_BOOTSTRAPPED", t("bootstrap.usersExist"))
            await sync_builtin(self.session)
            tenant = await find_by_code(self.session, FIRST_TENANT_CODE)
            if tenant is None:
                tenant = await self._add(Tenant(code=FIRST_TENANT_CODE, name=company))
        user, temp = await self.first_admin.create(tenant, admin, root_name=company, bootstrap=True)
        return Opened(tenant, user, temp, True)

    async def open_system(self, code: str, company: str, admin: AdminSpec) -> Opened:
        with platform_scope(self.session):
            await sync_builtin(self.session)
            if await self.session.scalar(select(Tenant.uuid).where(Tenant.is_system.is_(True))):
                raise Conflict("SYSTEM_TENANT_EXISTS", t("tenant.systemExists"))
            check_code(code)
            if await find_by_code(self.session, code):
                raise Conflict("TENANT_CODE_EXISTS", t("tenant.codeTaken", code=code))
            tenant = await self._add(Tenant(code=code, name=company, is_system=True))
        user, temp = await self.first_admin.create(tenant, admin, root_name=company, bootstrap=True)
        return Opened(tenant, user, temp, True)

    async def move_system(self, code: str) -> SystemMoved:
        code = code.strip().lower()
        with platform_scope(self.session):
            rows = list(
                await self.session.scalars(
                    select(Tenant)
                    .where(or_(Tenant.is_system.is_(True), Tenant.code == code))
                    .order_by(Tenant.id)
                    .with_for_update()
                )
            )
        target = next((tenant for tenant in rows if tenant.code == code), None)
        if target is None:
            raise NotFound("TENANT_NOT_FOUND", t("tenant.noSuchCode", code=code))
        if target.is_system:
            return SystemMoved(target, None, [])
        if not target.usable() or target.expires_at is not None:
            raise Conflict(
                "SYSTEM_TENANT_UNUSABLE",
                t(
                    "tenant.cannotBeSystem",
                    target_name=target.name,
                ),
            )
        previous = next((tenant for tenant in rows if tenant.is_system), None)
        target.is_system = True
        if previous is not None:
            previous.is_system = False
        await self.session.flush()
        apps = [a for a, _ in await self.apps.of_tenant(target.uuid) if a.system_only]
        await self._enable(target, apps)
        record(
            self.session,
            self.actor,
            "tenant.system_move",
            "tenant",
            target.uuid,
            target.name,
            code=target.code,
            previous=None if previous is None else previous.code,
            apps=[a.code for a in apps],
        )
        await self.session.flush()
        return SystemMoved(target, previous, apps)

    async def _add(self, tenant: Tenant) -> Tenant:
        tenant.status = TenantStatus.ACTIVE
        self.session.add(tenant)
        await self.session.flush()
        return tenant

    async def reissue_password(self, uuid: UUID) -> tuple[User, str]:
        tenant = await self.tenants.editable(uuid)
        admin = await self.first_admin.of(tenant)
        if self.first_admin.activated(admin):
            raise Conflict("ADMIN_ACTIVATED", t("tenant.adminActivated"))
        return admin, await self.first_admin.reissue(tenant, admin)

    async def switch_app(self, uuid: UUID, app_uuid: UUID, enabled: bool) -> None:
        tenant = await self.tenants.editable(uuid)
        app = await self.apps.find(app_uuid)
        if enabled:
            await self._enable(tenant, [app])
            return
        await self.apps.disable(tenant, [app])

    async def _enable(self, tenant: Tenant, apps: Sequence[App]) -> None:
        await self.apps.enable(tenant, apps)
        await self.first_admin.grant_app_roles(tenant, apps)

    async def _set_up_apps(self, tenant: Tenant, spec: TenantSpec) -> None:
        await self.apps.disable(tenant, await self.apps.find_by_codes(spec.blocked_apps))
        usable = [a for a, on in await self.apps.of_tenant(tenant.uuid) if on]
        await self.first_admin.grant_app_roles(tenant, usable)

    async def grant_admins(self, app: App) -> None:
        await self.first_admin.grant_everywhere(app, await self.apps.tenants_of(app))

    async def block(self, uuid: UUID) -> Tenant:
        return await self.tenants.block(uuid)

    async def purge(self, uuid: UUID) -> dict[str, int]:
        with platform_scope(self.session):
            tenant = await self.session.scalar(select(Tenant).where(Tenant.uuid == uuid))
            if tenant is None or tenant.status == TenantStatus.CLOSED:
                return {}
            tenant.assert_not_system(t("tenant.actionDelete"))
            if tenant.status == TenantStatus.ACTIVE:
                raise Conflict("TENANT_ACTIVE", t("tenant.disableFirst"))
            deleted: dict[str, int] = {}
            for purge in PURGES:
                deleted |= await purge(self.session, tenant.uuid)
            code = tenant.code
            tenant.status, tenant.admin_uuid, tenant.code = (
                TenantStatus.CLOSED,
                None,
                _retired(code, tenant.id),
            )
            tenant.version += 1
            record(
                self.session,
                self.actor,
                "tenant.delete",
                "tenant",
                tenant.uuid,
                tenant.name,
                code=code,
                deleted=deleted,
            )
            await self.session.flush()
        return deleted
