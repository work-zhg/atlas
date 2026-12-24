"""登录与令牌（c4-model/apigateway/code-auth.html）：访问 JWT + 刷新令牌，Web 和手机同一套。

★ 访问 JWT（15 分钟，Ed25519，auth/tokens.py）：网关本地验签，热路径不回调用户中心。
★ 刷新令牌（14 天，从登录起算、轮换不续期）存 PG 的 uc_session，只存 SHA-256：停用、重置密码、
  改密时按人删掉（sessions.py），立刻不能再换新的访问令牌。每次刷新都换一个新的；
  旧的留 refresh_grace_s 秒（两个标签页同时刷新、弱网重传），过了宽限期还拿旧的来 = 被盗用，
  整个会话作废。
★ 租户（租户设计 §08）：管理台登录 = 企业代码 + 账号 + 密码；账号只在租户内唯一。
  只有一个租户时可以不填企业代码。企业代码不存在与账号密码错误给同一句提示，不让人枚举租户。
"""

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
from ..security import hash_token, new_token
from ..settings import UCSettings
from ..states import Status
from ..tenants.directory import find_by_code, get_tenant, sole_tenant
from .logs import LoginLogs
from .sessions import SessionStore
from .tokens import AccessClaims, keyring

__all__ = ["Issued", "LoginService"]


@dataclass
class Issued:
    """登录或刷新的结果：一个访问 JWT + 一个刷新令牌（明文只在这次响应里出现）。"""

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
        """按企业代码进入租户（建立租户上下文）。只有一个租户时企业代码可省。"""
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
        """验访问令牌：只看签名和有效期。"""
        return keyring(self.settings).verify(access)

    async def refresh(self, raw: str | None) -> Issued:
        """用刷新令牌换一对新的。每次都轮换；用户停用、租户停用或到期、会话过期 → 401。"""
        if not raw:
            raise Unauthorized("REFRESH_INVALID", "登录已过期，请重新登录")
        digest = hash_token(raw)
        now = utcnow()
        with platform_scope(self.session):
            sess = await self.sessions.by_token(digest)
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
            fresh = new_token()
            sess.rotate(hash_token(fresh), now)
            await self.session.flush()
        access = self.access_token(user, sess.uuid, cred.must_change_password)
        return Issued(user, access, fresh, sess.uuid, cred.must_change_password)

    async def logout(self, refresh: str | None, *, session_uuid: UUID | None = None) -> None:
        """作废一个会话：按刷新令牌（登出、手机吊销），
        或按访问令牌里的 sid（刷新 Cookie 不在时）。"""
        with platform_scope(self.session):
            if refresh:
                await self.sessions.delete_by_token(hash_token(refresh))
            if session_uuid is not None:
                await self.sessions.delete_by_uuid(session_uuid)
