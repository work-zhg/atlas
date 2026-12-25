"""开通、停用、删除一个企业（c4-model/usercenter/code-provisioning.html）：编排各领域，自己没有表。

· 所有租户一律平等，没有平台租户；开通、停用、删除只有运营中心能做（经 api/ops.py），
  首次部署和系统租户用部署命令（__main__.py）
· 开通 = 同一事务内建租户、根部门、首个超级管理员（临时密码只返回这一次），开通应用；
  按调用方先生成的 uuid 幂等
· 自助注册（c4-model/opscenter/design-tenant-signup.html）：带上首个管理员自己设的密码，
  就用它、不生成临时密码、登录不要求改密；这样的首个管理员不能再补发临时密码
· 运营中心只碰租户本身，看不到租户里的人员与授权；进租户只为建根部门和首个管理员、
  删除时清掉全部数据
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..catalog.enablement import AppEnablement
from ..catalog.sync import sync_builtin
from ..common import require_text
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

#: 第一个租户的企业代码（u0004 迁移给存量数据建的也是它）
FIRST_TENANT_CODE = "default"


@dataclass(frozen=True)
class Opened:
    tenant: Tenant
    admin: User
    #: 只在这里出现一次；自己设了密码的、已经激活的为空
    temp_password: str | None
    #: 按 uuid 重做时为假
    created: bool


@dataclass(frozen=True)
class SystemMoved:
    tenant: Tenant
    #: 原来的系统租户；本来就是它（什么都没做）、或以前没有系统租户时为空
    previous: Tenant | None
    #: 跟着搬过来的「仅系统租户」的应用
    apps: list[App]


class TenantProvisioning:
    def __init__(self, session: AsyncSession, actor: Actor, settings: UCSettings) -> None:
        self.session = session
        self.actor = actor
        self.tenants = TenantDirectory(session, actor)
        self.apps = AppEnablement(session, actor)
        self.first_admin = FirstAdmin(session, actor, settings)

    # ───────────────────────────── 开通

    async def open(self, spec: TenantSpec) -> Opened:
        """★ 按 uuid 幂等（运营中心超时后会用同一个 uuid 重做）：已经建过就只补开通应用；首个管理员
        还没登录过就重发临时密码（上一次的可能没送到运营人员手里），登录过或密码是他自己设的就不再给。
        """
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
        await self.session.flush()
        record(self.session, self.actor, "tenant.create", "tenant", t.uuid, t.name, code=code)
        admin, temp = await self.first_admin.create(
            t, spec.admin, root_name=t.name, tenant_created=True
        )
        await self._enable(t, await self.apps.find_by_codes(spec.apps))
        return Opened(t, admin, temp, True)

    async def _reopen(self, t: Tenant, code: str, spec: TenantSpec) -> Opened:
        if t.code != code:
            raise Conflict("TENANT_UUID_CONFLICT", "这个租户 uuid 已被别的企业代码使用")
        await self._enable(t, await self.apps.find_by_codes(spec.apps))
        admin = await self.first_admin.of(t)
        # 自助注册的重做：密码是注册人自己设的，不能拿临时密码替掉
        if spec.admin.password or self.first_admin.activated(admin):
            return Opened(t, admin, None, False)
        return Opened(t, admin, await self.first_admin.reissue(t, admin), False)

    async def open_first(self, company: str, admin: AdminSpec) -> Opened:
        """首次部署：第一个租户（企业代码 default）、根部门与首个超级管理员（总体设计 §16）。

        ★ 只在「还没有任何用户」时允许执行，防止被误用来给自己加超级管理员。
        ★ 它是普通租户（租户隔离设计 §0：没有平台租户）；单租户部署只用它就够了。
        """
        with platform_scope(self.session):
            if await self.session.scalar(select(func.count()).select_from(User)):
                raise Conflict(
                    "ALREADY_BOOTSTRAPPED", "已经有用户了，bootstrap 只能在首次部署时执行"
                )
            await sync_builtin(self.session)
            # 升级上来的库迁移时已经有了；新库由这里建
            t = await find_by_code(self.session, FIRST_TENANT_CODE)
            if t is None:
                t = await self._add(Tenant(code=FIRST_TENANT_CODE, name=company))
        user, temp = await self.first_admin.create(t, admin, root_name=company, bootstrap=True)
        return Opened(t, user, temp, True)

    async def open_system(self, code: str, company: str, admin: AdminSpec) -> Opened:
        """系统租户（运营团队所在的租户，c4-model/opscenter/design-opscenter.html）。首个超级管理员
        在用户中心里给运营人员开账号、授运营模块。

        ★ 只能有一个系统租户、只能用部署命令定：运营接口改不了 is_system（否则运营中心能给任何
          租户开运营权限）。要换成已有的企业，用 move_system。
        """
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
        """把系统租户换成一个已有的企业：平台方自己就在用这个企业，不想再单独留一个运营企业。

        「仅系统租户」的应用（运营中心、KMS）跟着搬：原来那个开了哪些，新的就开哪些，原来的关掉。
        ★ 不搬人和授权：两个企业的人不是同一批，谁能进哪个运营模块由新企业的管理员重新授。
        ★ 换完以后新企业就不能停用、删除、设到期了；原来的变成普通企业，可以停用、删除。
        ★ 可以重跑：已经是系统租户就什么都不做。
        """
        code = code.strip().lower()
        with platform_scope(self.session):
            # 两行一起锁：同时跑两次也不会出现两个系统租户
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
        """这个企业开着的「仅系统租户」的应用。"""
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
        """补发首个管理员的临时密码（旧的作废）。他登录过之后拒绝：那时运营中心再也拿不到租户账号。"""
        t = await self.tenants.get(uuid)
        admin = await self.first_admin.of(t)
        if self.first_admin.activated(admin):
            raise Conflict(
                "ADMIN_ACTIVATED", "首个管理员已经登录过或自己设了密码，不能再补发临时密码"
            )
        return admin, await self.first_admin.reissue(t, admin)

    # ───────────────────────────── 应用

    async def switch_app(self, uuid: UUID, app_uuid: UUID, enabled: bool) -> None:
        t = await self.tenants.get(uuid)
        app = await self.apps.find(app_uuid)
        if enabled:
            await self._enable(t, [app])
            return
        await self.apps.disable(t, [app])

    async def _enable(self, t: Tenant, apps: Sequence[App]) -> None:
        if apps:
            await self.apps.enable(t, apps)
            await self.first_admin.grant_app_roles(t, apps)

    # ───────────────────────────── 停用、删除

    async def block(self, uuid: UUID) -> Tenant:
        return await self.tenants.block(uuid)

    async def purge(self, uuid: UUID) -> dict[str, int]:
        """删除租户：人、部门、岗位、角色、授权、数据权限、数字员工、日志，最后是租户本身。

        ★ 只删已停用的：先挡住入口，保证删的时候没有人还在写。
        ★ 幂等：已经删了返回空。数据量是一个组织的人和授权，一个事务删完。
        """
        with platform_scope(self.session):
            t = await self.session.scalar(select(Tenant).where(Tenant.uuid == uuid))
            if t is None:
                return {}
            t.assert_not_system("删除")
            if t.status == TenantStatus.ACTIVE:
                raise Conflict("TENANT_ACTIVE", "只能删除已停用的租户：先停用")
            deleted: dict[str, int] = {}
            for purge in PURGES:  # 一个领域一个，写死的几个
                deleted |= await purge(self.session, t.uuid)
            table = Tenant.table()
            await self.session.execute(table.delete().where(table.c.uuid == t.uuid))
            record(
                self.session,
                self.actor,
                "tenant.delete",
                "tenant",
                t.uuid,
                t.name,
                code=t.code,
                deleted=deleted,
            )
            await self.session.flush()
        return deleted
