from __future__ import annotations

from datetime import datetime, timedelta
from uuid import UUID

from atlas_base import utcnow
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..db.models import Credential, User
from ..errors import Conflict, Forbidden, Invalid, UCError, Unauthorized
from ..i18n import t
from ..kernel.audit import Actor, record
from ..security import hash_password, verify_password
from ..settings import UCSettings
from ..states import Status
from .lookup import get_person, human
from .password_policy import PasswordPolicy
from .ports import SessionRevoker

__all__ = ["CredentialRefused", "CredentialService"]


class CredentialRefused(Exception):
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

    async def issue_temp(self, user: User) -> str:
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

    async def authenticate(self, account: str, password: str) -> tuple[User, Credential]:
        user = (
            await self.session.execute(select(User).where(User.account == account))
        ).scalar_one_or_none()
        cred = await self.of(user.uuid) if user else None
        now = utcnow()
        if user is None or cred is None:
            raise CredentialRefused(
                Unauthorized("LOGIN_FAILED", t("login.wrong")), t("login.accountNotFound")
            )
        self._refuse_barred(user, cred, now)
        checked = cred.password_hash
        await self.session.commit()
        correct = await verify_password(checked, password or "")
        await self.session.refresh(user)
        await self.session.refresh(cred, with_for_update=True)
        now = utcnow()
        self._refuse_barred(user, cred, now)
        if not correct or cred.password_hash != checked:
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
                raise CredentialRefused(
                    Unauthorized(
                        "ACCOUNT_LOCKED",
                        t(
                            "login.nowLocked",
                            lock_after_failures=self.settings.lock_after_failures,
                        ),
                    ),
                    t("login.wrongPassword"),
                    user,
                )
            await self.session.flush()
            raise CredentialRefused(
                Unauthorized(
                    "LOGIN_FAILED",
                    t("login.wrongWithLeft", left=left),
                    left=left,
                ),
                t("login.wrongPassword"),
                user,
            )
        if (
            cred.must_change_password
            and cred.temp_expires_at is not None
            and cred.temp_expires_at < now
        ):
            raise CredentialRefused(
                Forbidden("TEMP_PASSWORD_EXPIRED", t("password.tempExpired")),
                t("login.tempPasswordExpired"),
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

    @staticmethod
    def _refuse_barred(user: User, cred: Credential, now: datetime) -> None:
        if user.status == Status.DISABLED:
            raise CredentialRefused(
                Forbidden("USER_DISABLED", t("login.disabledContactAdmin")),
                t("account.disabled"),
                user,
            )
        if cred.locked_until is None:
            return
        if cred.locked_until > now:
            minutes = max(1, int((cred.locked_until - now).total_seconds() // 60) + 1)
            raise CredentialRefused(
                Forbidden(
                    "ACCOUNT_LOCKED",
                    t("login.lockedRetryIn", minutes=minutes),
                ),
                t("login.accountLocked"),
                user,
            )
        cred.locked_until = None
        cred.failed_count = 0

    async def lift_lock(self, user: User) -> None:
        cred = await self.of(user.uuid)
        if cred is not None:
            cred.locked_until = None
            cred.failed_count = 0

    async def unlock(self, uuid: UUID) -> User:
        user = human(await get_person(self.session, uuid), t("digital.noLock"))
        if user.status == Status.DISABLED:
            raise Conflict("USER_DISABLED", t("user.enableFirst"))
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
        user = human(await get_person(self.session, uuid), t("digital.noPassword"))
        if user.status == Status.DISABLED:
            raise Conflict("USER_DISABLED", t("password.enableUserFirst"))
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
            raise Invalid("OLD_PASSWORD_WRONG", t("password.oldWrong"))
        self.policy.require(new)
        if await verify_password(cred.password_hash, new):
            raise Invalid("PASSWORD_POLICY", t("password.sameAsOld"), unmet=["与当前密码不同"])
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
