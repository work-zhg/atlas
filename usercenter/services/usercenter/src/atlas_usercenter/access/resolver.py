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
from ..i18n import t
from ..kernel.audit import Actor
from ..kernel.tenancy import platform_scope, set_tenant
from ..settings import UCSettings
from ..states import Status
from ..tenants.directory import get_tenant, sole_tenant
from .app_caller import AppCaller
from .credential import PersonCredential
from .principal import Principal

__all__ = ["CallerResolver"]


_CHANGE_ALLOWED = {"/api/v1/auth/me", "/api/v1/auth/password", "/api/v1/auth/logout"}


class CallerResolver:
    def __init__(self, session: AsyncSession, settings: UCSettings) -> None:
        self.session = session
        self.settings = settings

    async def person(self, request: Request) -> Principal:
        ident = PersonCredential.read(request, self.settings)
        with platform_scope(self.session):
            user = await self.session.scalar(select(User).where(User.uuid == ident.user_uuid))
            if user is None or user.status == Status.DISABLED:
                raise Unauthorized("NOT_LOGGED_IN", t("account.disabled"))
            if ident.tenant_uuid is not None and ident.tenant_uuid != user.tenant_uuid:
                raise Unauthorized("NOT_LOGGED_IN", t("common.signInFirst"))
            if ident.session_uuid is not None and not await SessionStore(self.session).alive(
                ident.session_uuid
            ):
                raise Unauthorized("NOT_LOGGED_IN", t("session.invalid"))
            cred = (
                await self.session.execute(
                    select(Credential).where(Credential.user_uuid == user.uuid)
                )
            ).scalar_one()
            tenant = await get_tenant(self.session, user.tenant_uuid)
        if not tenant.usable():
            raise Unauthorized("TENANT_DISABLED", t("tenant.disabledContactAdmin"))
        set_tenant(self.session, tenant.uuid)
        ident.check_csrf(request)
        if cred.must_change_password and request.url.path not in _CHANGE_ALLOWED:
            raise Forbidden("PASSWORD_CHANGE_REQUIRED", t("password.changeFirst"))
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
        missing = [op for op in ops if not principal.has(op)]
        if missing:
            raise Forbidden(
                "PERMISSION_DENIED",
                t("operation.missing", missing=list(missing)),
                missing=missing,
            )
        return principal

    async def app(self, request: Request, *, read_only: bool = False) -> AppCaller:
        app = await self.calling_app(request)
        with platform_scope(self.session):
            tenant = await self._tenant_of(request)
            blocked = not tenant.usable()
            if blocked and not read_only:
                raise Forbidden("TENANT_DISABLED", t("tenant.disabledOrExpired"))
            await AppEnablement.on(self.session).require(app, tenant)
        set_tenant(self.session, tenant.uuid)
        return AppCaller(app, tenant, request.headers.get("x-uid") or None, blocked)

    async def calling_app(self, request: Request) -> App:
        code = (request.headers.get("x-caller-app") or "").strip()
        if not code:
            raise Unauthorized("MISSING_CALLER_APP", t("caller.missing"))
        with platform_scope(self.session):
            app = await self.session.scalar(select(App).where(App.code == code))
        if app is None or app.status != Status.ACTIVE:
            raise Forbidden("APP_NOT_ALLOWED", t("app.unknownOrDisabled", code=code))
        return app

    async def _tenant_of(self, request: Request) -> Tenant:
        raw = request.headers.get("x-tenant-id") or ""
        if raw:
            try:
                return await get_tenant(self.session, UUID(raw))
            except (ValueError, NotFound) as exc:
                raise UCError("TENANT_NOT_FOUND", t("tenant.contextInvalid")) from exc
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
            raise UCError("MISSING_TENANT", t("tenant.contextMissing"))
        return tenant

    async def operator(self, request: Request) -> Actor:
        try:
            stamp: OperatorStamp = await OpsGuard(self.settings.ops_api_key).verify(request)
        except HTTPException as exc:
            cls = Unauthorized if exc.status_code == 401 else Forbidden
            raise cls("OPS_NOT_ALLOWED", str(exc.detail)) from exc
        return Actor.ops(stamp.operator_uuid, stamp.operator_name, stamp.operation_uuid)
