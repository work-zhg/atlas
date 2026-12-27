from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta
from uuid import UUID

from atlas_base import utcnow
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..db.models import Credential, Tenant, User
from ..directory.credentials import CredentialRefused, CredentialService
from ..errors import Forbidden, Unauthorized
from ..kernel.audit import Actor
from ..kernel.tenancy import platform_scope, set_tenant
from ..security import hash_token
from ..settings import UCSettings
from ..states import Status
from ..tenants.directory import find_by_code, get_tenant, sole_tenant
from .logs import LoginLogs
from .sessions import SessionStore
from .tokens import AccessClaims, keyring

__all__ = ["Issued", "LoginService"]


@dataclass
class Issued:
    user: User
    access_token: str
    refresh_token: str
    session_uuid: UUID
    must_change_password: bool


class LoginService:
    def __init__(self, session: AsyncSession, settings: UCSettings) -> None:
        self.session = session
        self.settings = settings
        self.sessions = SessionStore(session)
        self.logs = LoginLogs(session)
        self.credentials = CredentialService(session, Actor.system(), settings, self.sessions)

    async def enter_tenant(self, code: str | None, account: str, ip: str | None) -> Tenant:
        with platform_scope(self.session):
            tenant = (
                await find_by_code(self.session, code) if code else await sole_tenant(self.session)
            )
        if tenant is None:
            self.logs.add(
                account.strip().lower(), None, ip, False, "企业代码不存在" if code else "缺企业代码"
            )
            if not code:
                raise Unauthorized("TENANT_REQUIRED", "请填写企业代码")
            raise Unauthorized("LOGIN_FAILED", "企业代码、账号或密码错误")
        set_tenant(self.session, tenant.uuid)
        if not tenant.usable():
            self.logs.add(account.strip().lower(), None, ip, False, "租户已停用")
            raise Forbidden("TENANT_DISABLED", "企业账号已停用或已到期，请联系管理员")
        return tenant

    async def login(
        self, account: str, password: str, ip: str | None, tenant_code: str | None = None
    ) -> Issued:
        await self.enter_tenant(tenant_code, account, ip)
        account = (account or "").strip().lower()
        try:
            user, cred = await self.credentials.authenticate(account, password)
        except CredentialRefused as exc:
            self.logs.add(account, exc.user, ip, False, exc.reason)
            await self.session.flush()
            raise exc.error from exc
        user.last_login_at = utcnow()
        user.last_login_ip = ip
        self.logs.add(account, user, ip, True)
        sess, refresh = await self.sessions.open(user.uuid, ip, self.settings.refresh_days)
        access = self.access_token(user, sess.uuid, cred.must_change_password)
        return Issued(user, access, refresh, sess.uuid, cred.must_change_password)

    def access_token(self, user: User, session_uuid: UUID | None, must_change: bool) -> str:
        return keyring(self.settings).issue(user.uuid, user.tenant_uuid, session_uuid, must_change)

    def verify(self, access: str) -> AccessClaims:
        return keyring(self.settings).verify(access)

    async def refresh(self, raw: str | None) -> Issued:
        if not raw:
            raise Unauthorized("REFRESH_INVALID", "登录已过期，请重新登录")
        digest = hash_token(raw)
        now = utcnow()
        with platform_scope(self.session):
            sess = await self.sessions.lock_by_token(digest)
            if sess is None or sess.expires_at < now:
                raise Unauthorized("REFRESH_INVALID", "登录已过期，请重新登录")
            if sess.reused(digest, now, timedelta(seconds=self.settings.refresh_grace_s)):
                await self.sessions.delete(sess)
                raise Unauthorized("REFRESH_REUSED", "登录状态异常，请重新登录")
            user = await self.session.scalar(select(User).where(User.uuid == sess.user_uuid))
            cred = await self.session.scalar(
                select(Credential).where(Credential.user_uuid == sess.user_uuid)
            )
            if user is None or cred is None or user.status == Status.DISABLED:
                raise Unauthorized("REFRESH_INVALID", "账号已停用")
            tenant = await get_tenant(self.session, user.tenant_uuid)
            if not tenant.usable():
                raise Unauthorized("TENANT_DISABLED", "企业账号已停用或已到期，请联系管理员")
            fresh = keyring(self.settings).next_refresh(raw)
            fresh_digest = hash_token(fresh)
            if sess.token_hash != fresh_digest:
                sess.rotate(fresh_digest, now)
                await self.session.flush()
        access = self.access_token(user, sess.uuid, cred.must_change_password)
        return Issued(user, access, fresh, sess.uuid, cred.must_change_password)

    async def logout(self, refresh: str | None, *, session_uuid: UUID | None = None) -> None:
        with platform_scope(self.session):
            if refresh:
                await self.sessions.delete_by_token(hash_token(refresh))
            if session_uuid is not None:
                await self.sessions.delete_by_uuid(session_uuid)
