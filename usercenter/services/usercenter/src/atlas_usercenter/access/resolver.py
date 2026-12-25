"""每个请求先在这里认出是谁在调用（c4-model/usercenter/code-access.html CallerResolver）。

★ 租户上下文在这里建立（租户设计 §06）：管理台取登录用户所属租户，开放接口取请求头里的租户
  （内网身份传递 §3）。之后的一切查询自动限定在该租户内 —— 租户永远不从请求参数读取。
"""

from __future__ import annotations

from uuid import UUID

from atlas_opsapi import OperatorStamp, OpsGuard
from fastapi import HTTPException, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..auth.sessions import SessionStore
from ..authz.effective import EffectivePermissions
from ..catalog.builtin import uc_app
from ..catalog.enablement import AppEnablement
from ..db.models import App, Credential, Tenant, User
from ..errors import Forbidden, NotFound, UCError, Unauthorized
from ..kernel.audit import Actor
from ..kernel.tenancy import platform_scope, set_tenant
from ..settings import UCSettings
from ..states import Status
from ..tenants.directory import get_tenant, sole_tenant
from .app_caller import AppCaller
from .credential import PersonCredential
from .principal import Principal

__all__ = ["CallerResolver"]


#: 须改密时仍可访问的接口
_CHANGE_ALLOWED = {"/api/v1/auth/me", "/api/v1/auth/password", "/api/v1/auth/logout"}


class CallerResolver:
    def __init__(self, session: AsyncSession, settings: UCSettings) -> None:
        self.session = session
        self.settings = settings

    # ───────────────────────────── 登录的人（管理台、个人中心）

    async def person(self, request: Request) -> Principal:
        ident = PersonCredential.read(request, self.settings)
        # 解析身份时还不知道租户：在平台范围内查到用户，随即切到他的租户
        with platform_scope(self.session):
            user = await self.session.scalar(select(User).where(User.uuid == ident.user_uuid))
            if user is None or user.status == Status.DISABLED:
                raise Unauthorized("NOT_LOGGED_IN", "账号已停用")
            if ident.tenant_uuid is not None and ident.tenant_uuid != user.tenant_uuid:
                raise Unauthorized("NOT_LOGGED_IN", "请先登录")
            # 访问令牌带着会话：会话被删了（登出、改密、重置密码）就立刻不认，不等令牌过期
            if ident.session_uuid is not None and not await SessionStore(self.session).alive(
                ident.session_uuid
            ):
                raise Unauthorized("NOT_LOGGED_IN", "登录已失效，请重新登录")
            cred = (
                await self.session.execute(
                    select(Credential).where(Credential.user_uuid == user.uuid)
                )
            ).scalar_one()
            tenant = await get_tenant(self.session, user.tenant_uuid)
        if not tenant.usable():
            raise Unauthorized("TENANT_DISABLED", "企业账号已停用或已到期，请联系管理员")
        set_tenant(self.session, tenant.uuid)
        ident.check_csrf(request)
        if cred.must_change_password and request.url.path not in _CHANGE_ALLOWED:
            raise Forbidden("PASSWORD_CHANGE_REQUIRED", "请先修改密码")
        snap = await EffectivePermissions(self.session).snapshot(user, await uc_app(self.session))
        return Principal(
            user=user,
            credential=cred,
            tenant=tenant,
            operations=frozenset(snap.permissions),
            menus=snap.menus,
            session_uuid=ident.session_uuid,
            carrier=ident.carrier,
        )

    @staticmethod
    def require(principal: Principal, *ops: str) -> Principal:
        """操作码鉴权：前端隐藏只负责「看不到」，接口在这里再鉴权一次。"""
        missing = [op for op in ops if not principal.has(op)]
        if missing:
            raise Forbidden(
                "PERMISSION_DENIED", f"缺少操作权限：{'、'.join(missing)}", missing=missing
            )
        return principal

    # ───────────────────────────── 应用（开放接口）

    async def app(self, request: Request, *, read_only: bool = False) -> AppCaller:
        """请求头 X-Caller-App → 应用，租户见 _tenant_of（内网身份传递 §3、§11）。

        ★ 内网免令牌：调用方是谁只看 X-Caller-App（应用编码），网关不转发 /open/*。
          应用须存在、未停用，且已对该租户开通，否则 403。本请求随后的一切都限定在该租户内。
        ★ 租户停用、到期：一律 403；read_only（授权快照、操作码判定、数据权限的查询）不报错，
          标上 blocked，结果是「无权限」。业务系统不知道租户状态、只认权限：它们问到的是「这个人
          没有权限」，和普通的无权限走同一条路，而不是「用户中心出错了」。
        """
        app = await self.calling_app(request)
        with platform_scope(self.session):
            tenant = await self._tenant_of(request)
            blocked = not tenant.usable()
            if blocked and not read_only:
                raise Forbidden("TENANT_DISABLED", "租户已停用或已到期")
            await AppEnablement.on(self.session).require(app, tenant)
        set_tenant(self.session, tenant.uuid)
        return AppCaller(app, tenant, request.headers.get("x-uid") or None, blocked)

    async def calling_app(self, request: Request) -> App:
        """只认是哪个应用，不要租户：给「开通了本应用的租户有哪些」用，问的时候还不知道要服务哪个租户。
        ★ 这里不建立租户上下文，用它的接口查不到任何租户内的数据。"""
        code = (request.headers.get("x-caller-app") or "").strip()
        if not code:
            raise Unauthorized("MISSING_CALLER_APP", "缺少调用方应用（X-Caller-App）")
        with platform_scope(self.session):
            app = await self.session.scalar(select(App).where(App.code == code))
        if app is None or app.status != Status.ACTIVE:
            raise Forbidden("APP_NOT_ALLOWED", f"应用 {code} 不存在或已停用")
        return app

    async def _tenant_of(self, request: Request) -> Tenant:
        """开放接口的租户：X-Tenant-Id → X-Uid 所属租户 → 唯一租户（单租户部署）。

        ★ 后台任务（TeamFlow 监督器、Atlas 的 run）只记得 uid，不另存租户：用户只属于一个租户，
          按 uid 推出来的与网关写入的一致。都没有且有多个租户时 400。
        """
        raw = request.headers.get("x-tenant-id") or ""
        if raw:
            try:
                return await get_tenant(self.session, UUID(raw))
            except (ValueError, NotFound) as exc:
                raise UCError("TENANT_NOT_FOUND", "X-Tenant-Id 不是有效的租户") from exc
        if uid := request.headers.get("x-uid"):
            try:
                stmt = select(User.tenant_uuid).where(User.uuid == UUID(uid))
                tenant_uuid = await self.session.scalar(stmt)
            except ValueError:
                tenant_uuid = None
            if tenant_uuid is not None:
                return await get_tenant(self.session, tenant_uuid)
        tenant = await sole_tenant(self.session)
        if tenant is None:
            raise UCError("MISSING_TENANT", "缺少租户上下文（X-Tenant-Id）")
        return tenant

    # ───────────────────────────── 运营人员（运营接口）

    async def operator(self, request: Request) -> Actor:
        """只认运营中心：核对签名和 5 分钟时间窗（atlas_opsapi）。

        ★ 网关不转发 /ops/*；内网请求头（X-Caller-App、X-Uid）在这里一概不认。
        → 审计主体：运营账号，detail 里记运营人员的名字和运营中心的租户操作。
        """
        try:
            stamp: OperatorStamp = await OpsGuard(self.settings.ops_api_key).verify(request)
        except HTTPException as exc:
            cls = Unauthorized if exc.status_code == 401 else Forbidden
            raise cls("OPS_NOT_ALLOWED", str(exc.detail)) from exc
        return Actor.ops(stamp.operator_uuid, stamp.operator_name, stamp.operation_uuid)
