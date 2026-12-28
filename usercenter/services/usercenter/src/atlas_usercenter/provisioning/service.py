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
from ..kernel.audit import Actor, record
from ..kernel.tenancy import platform_scope
from ..settings import UCSettings
from ..states import Status, TenantStatus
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
                raise Conflict("TENANT_CODE_EXISTS", "企业代码已存在")
        t = Tenant(
            uuid=spec.uuid,
            code=code,
            name=require_text(spec.name, "name", "租户名称", 64),
            status=TenantStatus.ACTIVE,
            max_users=check_quota(spec.max_users),
            expires_at=spec.expires_at,
        )
        self.session.add(t)
        try:
            await self.session.flush()
        except IntegrityError as exc:
            if violated(exc, "uc_tenant_code"):
                raise Conflict("TENANT_CODE_EXISTS", "企业代码已存在") from exc
            raise
        record(self.session, self.actor, "tenant.create", "tenant", t.uuid, t.name, code=code)
        admin, temp = await self.first_admin.create(
            t, spec.admin, root_name=t.name, tenant_created=True
        )
        await self._enable(t, await self.apps.find_by_codes(spec.apps))
        return Opened(t, admin, temp, True)

    async def _reopen(self, t: Tenant, code: str, spec: TenantSpec) -> Opened:
        if t.code != code:
            raise Conflict("TENANT_UUID_CONFLICT", "这个租户 uuid 已被别的企业代码使用")
        if t.status == TenantStatus.CLOSED:
            raise Conflict("TENANT_CLOSED", "企业已关闭，不能再改")
        await self._enable(t, await self.apps.find_by_codes(spec.apps))
        admin = await self.first_admin.of(t)
        if spec.admin.password or self.first_admin.activated(admin):
            return Opened(t, admin, None, False)
        return Opened(t, admin, await self.first_admin.reissue(t, admin), False)

    async def open_first(self, company: str, admin: AdminSpec) -> Opened:
        with platform_scope(self.session):
            if await self.session.scalar(select(func.count()).select_from(User)):
                raise Conflict(
                    "ALREADY_BOOTSTRAPPED", "已经有用户了，bootstrap 只能在首次部署时执行"
                )
            await sync_builtin(self.session)
            t = await find_by_code(self.session, FIRST_TENANT_CODE)
            if t is None:
                t = await self._add(Tenant(code=FIRST_TENANT_CODE, name=company))
        user, temp = await self.first_admin.create(t, admin, root_name=company, bootstrap=True)
        return Opened(t, user, temp, True)

    async def open_system(self, code: str, company: str, admin: AdminSpec) -> Opened:
        with platform_scope(self.session):
            await sync_builtin(self.session)
            if await self.session.scalar(select(Tenant.uuid).where(Tenant.is_system.is_(True))):
                raise Conflict("SYSTEM_TENANT_EXISTS", "已经有系统租户了")
            check_code(code)
            if await find_by_code(self.session, code):
                raise Conflict("TENANT_CODE_EXISTS", f"企业代码 {code} 已被占用")
            t = await self._add(Tenant(code=code, name=company, is_system=True))
        user, temp = await self.first_admin.create(t, admin, root_name=company, bootstrap=True)
        return Opened(t, user, temp, True)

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
        target = next((t for t in rows if t.code == code), None)
        if target is None:
            raise NotFound("TENANT_NOT_FOUND", f"没有企业代码是 {code} 的企业")
        if target.is_system:
            return SystemMoved(target, None, [])
        if not target.usable() or target.expires_at is not None:
            raise Conflict(
                "SYSTEM_TENANT_UNUSABLE",
                f"「{target.name}」已停用或设了到期时间，不能当系统租户：先启用、去掉到期时间",
            )
        previous = next((t for t in rows if t.is_system), None)
        apps = [] if previous is None else await self._system_only_apps(previous)
        target.is_system = True
        if previous is not None:
            previous.is_system = False
        await self.session.flush()
        await self._enable(target, apps)
        if previous is not None:
            await self.apps.disable(previous, apps)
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

    async def _system_only_apps(self, t: Tenant) -> list[App]:
        return [
            app
            for app, opened in await self.apps.of_tenant(t.uuid)
            if app.system_only and opened is not None and opened.status == Status.ACTIVE
        ]

    async def _add(self, t: Tenant) -> Tenant:
        t.status = TenantStatus.ACTIVE
        self.session.add(t)
        await self.session.flush()
        return t

    async def reissue_password(self, uuid: UUID) -> tuple[User, str]:
        t = await self.tenants.editable(uuid)
        admin = await self.first_admin.of(t)
        if self.first_admin.activated(admin):
            raise Conflict(
                "ADMIN_ACTIVATED", "首个管理员已经登录过或自己设了密码，不能再补发临时密码"
            )
        return admin, await self.first_admin.reissue(t, admin)

    async def switch_app(self, uuid: UUID, app_uuid: UUID, enabled: bool) -> None:
        t = await self.tenants.editable(uuid)
        app = await self.apps.find(app_uuid)
        if enabled:
            await self._enable(t, [app])
            return
        await self.apps.disable(t, [app])

    async def _enable(self, t: Tenant, apps: Sequence[App]) -> None:
        if apps:
            await self.apps.enable(t, apps)
            await self.first_admin.grant_app_roles(t, apps)

    async def block(self, uuid: UUID) -> Tenant:
        return await self.tenants.block(uuid)

    async def purge(self, uuid: UUID) -> dict[str, int]:
        with platform_scope(self.session):
            t = await self.session.scalar(select(Tenant).where(Tenant.uuid == uuid))
            if t is None or t.status == TenantStatus.CLOSED:
                return {}
            t.assert_not_system("删除")
            if t.status == TenantStatus.ACTIVE:
                raise Conflict("TENANT_ACTIVE", "只能删除已停用的租户：先停用")
            deleted: dict[str, int] = {}
            for purge in PURGES:
                deleted |= await purge(self.session, t.uuid)
            code = t.code
            t.status, t.admin_uuid, t.code = TenantStatus.CLOSED, None, _retired(code, t.id)
            t.version += 1
            record(
                self.session,
                self.actor,
                "tenant.delete",
                "tenant",
                t.uuid,
                t.name,
                code=code,
                deleted=deleted,
            )
            await self.session.flush()
        return deleted
