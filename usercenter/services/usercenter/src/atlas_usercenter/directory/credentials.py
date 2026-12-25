"""密码的核对、修改、重置、解锁（c4-model/usercenter/code-directory.html CredentialService）。

★ 只有这里写凭据：错误次数、锁定、要不要改密原先登录和用户两个模块都在改。
★ 改密、重置后作废会话：只提要求（SessionRevoker），不认识会话表。
"""

from __future__ import annotations

from datetime import datetime, timedelta
from uuid import UUID

from atlas_base import utcnow
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..db.models import Credential, User
from ..errors import Conflict, Forbidden, Invalid, UCError, Unauthorized
from ..kernel.audit import Actor, record
from ..security import hash_password, verify_password
from ..settings import UCSettings
from ..states import Status
from .lookup import get_person, human
from .password_policy import PasswordPolicy
from .ports import SessionRevoker

__all__ = ["CredentialRefused", "CredentialService"]


class CredentialRefused(Exception):
    """密码核对没通过。error 给登录的人看；reason、user 给登录记录用（账号不存在时没有 user）。"""

    def __init__(self, error: UCError, reason: str, user: User | None = None) -> None:
        super().__init__(reason)
        self.error = error
        self.reason = reason
        self.user = user


class CredentialService:
    def __init__(
        self, session: AsyncSession, actor: Actor, settings: UCSettings, revoker: SessionRevoker
    ) -> None:
        self.session = session
        self.actor = actor
        self.settings = settings
        self.policy = PasswordPolicy(settings)
        self.revoker = revoker

    async def of(self, user_uuid: UUID) -> Credential | None:
        return (
            await self.session.execute(select(Credential).where(Credential.user_uuid == user_uuid))
        ).scalar_one_or_none()

    # ───────────────────────────── 发密码（建人时）

    async def issue_temp(self, user: User) -> str:
        """给一个临时密码（只在这次返回）：第一次登录要改成自己的。"""
        temp = self.policy.temp_password()
        self.session.add(
            Credential(
                user_uuid=user.uuid,
                password_hash=await hash_password(temp),
                must_change_password=True,
                temp_expires_at=self._temp_expires(),
            )
        )
        await self.session.flush()
        return temp

    async def set_own(self, user: User, password: str) -> None:
        """他自己设的密码（调用方已经按规则查过）：登录时不要求改密，建好就算激活。"""
        now = utcnow()
        user.activated_at = now
        self.session.add(
            Credential(
                user_uuid=user.uuid,
                password_hash=await hash_password(password),
                must_change_password=False,
                password_changed_at=now,
            )
        )
        await self.session.flush()

    def _temp_expires(self) -> datetime:
        return utcnow() + timedelta(days=self.settings.temp_password_days)

    # ───────────────────────────── 核对（登录）

    async def authenticate(self, account: str, password: str) -> tuple[User, Credential]:
        """账号（已经转成小写）+ 密码 → 这个人。没通过抛 CredentialRefused。

        ★ 失败计数、锁定要落库：调用方先提交再把错误抛给请求（api/auth.py）。
        """
        user = (
            await self.session.execute(select(User).where(User.account == account))
        ).scalar_one_or_none()
        cred = await self.of(user.uuid) if user else None
        now = utcnow()
        if user is None or cred is None:
            raise CredentialRefused(
                Unauthorized("LOGIN_FAILED", "企业代码、账号或密码错误"), "账号不存在"
            )
        if user.status == Status.DISABLED:
            raise CredentialRefused(
                Forbidden("USER_DISABLED", "账号已停用，请联系管理员"), "账号已停用", user
            )
        if cred.locked_until is not None:
            if cred.locked_until > now:
                minutes = max(1, int((cred.locked_until - now).total_seconds() // 60) + 1)
                raise CredentialRefused(
                    Forbidden(
                        "ACCOUNT_LOCKED", f"账号已锁定，请 {minutes} 分钟后重试或联系管理员解锁"
                    ),
                    "账号已锁定",
                    user,
                )
            cred.locked_until = None
            cred.failed_count = 0
        if not await verify_password(cred.password_hash, password or ""):
            cred.failed_count += 1
            left = self.settings.lock_after_failures - cred.failed_count
            if left <= 0:
                cred.locked_until = now + timedelta(minutes=self.settings.lock_minutes)
                cred.failed_count = 0
                record(
                    self.session,
                    Actor.system(),
                    "user.lock",
                    "user",
                    user.uuid,
                    f"{user.name}（{user.account}）",
                    reason=f"连续 {self.settings.lock_after_failures} 次密码错误",
                )
                await self.session.flush()
                # ★ 触发锁定的这一次也是「凭据不对」：回 401，网关按 IP 数登录失败时算得上它
                #   （已经锁定的账号不验密码，回 403、不计数）
                raise CredentialRefused(
                    Unauthorized(
                        "ACCOUNT_LOCKED",
                        f"连续 {self.settings.lock_after_failures} 次密码错误，账号已锁定",
                    ),
                    "密码错误",
                    user,
                )
            await self.session.flush()
            raise CredentialRefused(
                Unauthorized(
                    "LOGIN_FAILED", f"企业代码、账号或密码错误（再错 {left} 次将锁定）", left=left
                ),
                "密码错误",
                user,
            )
        if (
            cred.must_change_password
            and cred.temp_expires_at is not None
            and cred.temp_expires_at < now
        ):
            raise CredentialRefused(
                Forbidden("TEMP_PASSWORD_EXPIRED", "临时密码已过期，请联系管理员重置"),
                "临时密码已过期",
                user,
            )
        if (
            self.settings.password_expire_days > 0
            and cred.password_changed_at is not None
            and cred.password_changed_at + timedelta(days=self.settings.password_expire_days) < now
        ):
            cred.must_change_password = True
        cred.failed_count = 0
        return user, cred

    async def lift_lock(self, user: User) -> None:
        cred = await self.of(user.uuid)
        if cred is not None:
            cred.locked_until = None
            cred.failed_count = 0

    async def unlock(self, uuid: UUID) -> User:
        user = human(await get_person(self.session, uuid), "数字员工不能登录，没有锁定")
        if user.status == Status.DISABLED:
            raise Conflict("USER_DISABLED", "已停用的用户请先启用")
        await self.lift_lock(user)
        record(
            self.session,
            self.actor,
            "user.unlock",
            "user",
            user.uuid,
            f"{user.name}（{user.account}）",
        )
        await self.session.flush()
        return user

    async def reset(self, uuid: UUID) -> tuple[User, str, datetime]:
        """换成一个新的临时密码。

        ★ 管理员在页面上重置走 PersonService.reset_password：那里先查有没有资格动这个人。
        """
        # ★ 数字员工没有凭据就不能登录 —— 重置密码会给它建一份，必须挡住
        user = human(await get_person(self.session, uuid), "数字员工不能登录，没有密码")
        if user.status == Status.DISABLED:
            raise Conflict("USER_DISABLED", "已停用的用户不能重置密码，请先启用")
        temp = self.policy.temp_password()
        cred = await self.of(user.uuid)
        expires = self._temp_expires()
        if cred is None:
            cred = Credential(user_uuid=user.uuid, password_hash="")
            self.session.add(cred)
        cred.password_hash = await hash_password(temp)
        cred.must_change_password = True
        cred.temp_expires_at = expires
        cred.failed_count = 0
        cred.locked_until = None
        await self.revoker.revoke(user.uuid)
        record(
            self.session,
            self.actor,
            "user.reset_password",
            "user",
            user.uuid,
            f"{user.name}（{user.account}）",
        )
        await self.session.flush()
        return user, temp, expires

    async def change(self, user: User, old: str, new: str, *, keep_session: UUID | None) -> None:
        cred = await self.of(user.uuid)
        if cred is None or not await verify_password(cred.password_hash, old):
            raise Invalid("OLD_PASSWORD_WRONG", "当前密码错误")
        self.policy.require(new)
        if await verify_password(cred.password_hash, new):
            raise Invalid("PASSWORD_POLICY", "新密码不能与当前密码相同", unmet=["与当前密码不同"])
        cred.password_hash = await hash_password(new)
        cred.must_change_password = False
        cred.temp_expires_at = None
        cred.password_changed_at = utcnow()
        first = user.activated_at is None
        if first:
            user.activated_at = utcnow()
        await self.revoker.revoke(user.uuid, keep=keep_session)
        record(
            self.session,
            Actor.user(user.uuid),
            "user.activate" if first else "user.change_password",
            "user",
            user.uuid,
            f"{user.name}（{user.account}）",
        )
        await self.session.flush()
