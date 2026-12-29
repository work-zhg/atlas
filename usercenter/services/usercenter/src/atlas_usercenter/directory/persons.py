from __future__ import annotations

import builtins
from dataclasses import dataclass
from datetime import datetime
from typing import Any, TypedDict
from uuid import UUID

from atlas_base import utcnow
from sqlalchemy import and_, case, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from ..common import (
    ACCOUNT_RE,
    EMAIL_RE,
    PHONE_RE,
    Page,
    advisory_lock,
    require_text,
    violated,
)
from ..db.models import Credential, Dept, User
from ..errors import Conflict, Invalid, NotFound
from ..i18n import t
from ..kernel.audit import Actor, mask_email, mask_phone, record
from ..kernel.tenancy import current_tenant
from ..states import PersonStatus, Status, UserType
from ..tenants.directory import get_tenant
from .credentials import CredentialService
from .leader_rule import LeaderRule
from .lookup import get_person, human
from .ports import AccessGuard, SessionRevoker

__all__ = ["PersonCounts", "PersonPage", "PersonService"]


class PersonCounts(TypedDict):
    """每种状态有几个人：状态筛选后面的数字，不随选中的状态变。"""

    all: int
    active: int
    pending: int
    locked: int
    disabled: int


@dataclass(frozen=True)
class PersonPage:
    total: int
    counts: PersonCounts
    rows: list[tuple[User, Credential | None]]


class PersonService:
    def __init__(
        self,
        session: AsyncSession,
        actor: Actor,
        credentials: CredentialService,
        revoker: SessionRevoker,
        guard: AccessGuard,
    ) -> None:
        self.session = session
        self.actor = actor
        self.credentials = credentials
        self.revoker = revoker
        self.guard = guard

    async def get(self, uuid: UUID) -> User:
        return await get_person(self.session, uuid)

    def _status_expr(self):
        now = utcnow()
        return case(
            (User.status == Status.DISABLED, PersonStatus.DISABLED),
            (Credential.locked_until > now, PersonStatus.LOCKED),
            (
                and_(User.activated_at.is_(None), User.user_type == UserType.HUMAN),
                PersonStatus.PENDING,
            ),
            else_=PersonStatus.ACTIVE,
        )

    async def list(
        self,
        *,
        status: str | None,
        dept_uuid: UUID | None,
        q: str | None,
        page: Page,
        user_type: str = "human",
    ) -> PersonPage:
        st = self._status_expr().label("display_status")
        base = (
            select(User, Credential, st)
            .outerjoin(Credential, Credential.user_uuid == User.uuid)
            .where(User.user_type == user_type)
        )
        if dept_uuid is not None:
            path = await self.session.scalar(select(Dept.path).where(Dept.uuid == dept_uuid))
            if path is None:
                raise NotFound("DEPT_NOT_FOUND", t("dept.notFound"))
            base = base.join(Dept, Dept.uuid == User.dept_uuid).where(Dept.path.like(path + "%"))
        if q:
            like = f"%{q.strip().lower()}%"
            base = base.where(
                or_(
                    func.lower(User.name).like(like),
                    User.account.like(like),
                    User.email.like(like),
                    func.coalesce(User.phone, "").like(like),
                )
            )
        sub = base.subquery()
        by_status = await self.session.execute(
            select(sub.c.display_status, func.count()).group_by(sub.c.display_status)
        )
        found: dict[str, int] = dict(by_status.tuples().all())
        counts: PersonCounts = {
            "all": sum(found.values()),
            "active": found.get(PersonStatus.ACTIVE, 0),
            "pending": found.get(PersonStatus.PENDING, 0),
            "locked": found.get(PersonStatus.LOCKED, 0),
            "disabled": found.get(PersonStatus.DISABLED, 0),
        }
        if status and status != "all":
            base = base.where(st == status)
        total = await self.session.scalar(select(func.count()).select_from(base.subquery()))
        rows = (
            await self.session.execute(
                base.order_by(User.created_at.desc(), User.id.desc())
                .offset(page.offset)
                .limit(page.limit)
            )
        ).all()
        return PersonPage(total or 0, counts, [(u, cred) for u, cred, _ in rows])

    def _check_profile(
        self, data: dict[str, Any], *, creating: bool, email_optional: bool = False
    ) -> dict[str, Any]:
        out: dict[str, Any] = {}
        if creating or "name" in data:
            out["name"] = require_text(data.get("name"), "name", t("user.name"), 32)
        if creating:
            account = (data.get("account") or "").strip()
            if not ACCOUNT_RE.match(account):
                raise Invalid(
                    "VALIDATION_FAILED",
                    t("account.format"),
                    field="account",
                )
            out["account"] = account
        if creating and email_optional and not (data.get("email") or "").strip():
            out["email"] = None
        elif creating or "email" in data:
            email = (data.get("email") or "").strip().lower()
            if not EMAIL_RE.match(email) or len(email) > 128:
                raise Invalid("VALIDATION_FAILED", t("user.emailFormat"), field="email")
            out["email"] = email
        if "phone" in data:
            phone = (data.get("phone") or "").strip() or None
            if phone and not PHONE_RE.match(phone):
                raise Invalid("VALIDATION_FAILED", t("user.phoneFormat"), field="phone")
            out["phone"] = phone
        if creating or "dept_uuid" in data:
            if not data.get("dept_uuid"):
                raise Invalid("VALIDATION_FAILED", t("user.chooseDept"), field="dept_id")
            out["dept_uuid"] = data["dept_uuid"]
        return out

    async def _check_unique(
        self, *, account: str | None = None, email: str | None = None, exclude: UUID | None = None
    ) -> None:
        if account and await self.session.scalar(select(User.uuid).where(User.account == account)):
            raise _account_taken()
        if email:
            stmt = select(User.uuid).where(User.email == email)
            if exclude:
                stmt = stmt.where(User.uuid != exclude)
            if await self.session.scalar(stmt):
                raise _email_taken()

    async def _save(self) -> None:
        try:
            await self.session.flush()
        except IntegrityError as exc:
            if violated(exc, "uq_uc_user_account"):
                raise _account_taken() from exc
            if violated(exc, "uq_uc_user_email"):
                raise _email_taken() from exc
            raise

    async def _check_dept(self, dept_uuid: UUID) -> Dept:
        dept = (
            await self.session.execute(select(Dept).where(Dept.uuid == dept_uuid))
        ).scalar_one_or_none()
        if dept is None:
            raise Invalid("DEPT_NOT_FOUND", t("dept.notFound"), field="dept_id")
        return dept

    async def _check_quota(self) -> None:
        tid = current_tenant(self.session)
        if tid is None:
            return
        quota = (await get_tenant(self.session, tid)).max_users
        if quota is None:
            return
        await advisory_lock(self.session, f"uc_quota:{tid}")
        active = await self.session.scalar(
            select(func.count())
            .select_from(User)
            .where(User.status == Status.ACTIVE, User.user_type == UserType.HUMAN)
        )
        if int(active or 0) >= quota:
            raise Conflict("TENANT_QUOTA_EXCEEDED", t("tenant.userLimit", quota=quota))

    async def create(self, data: dict[str, Any]) -> tuple[User, str]:
        user = await self._add(data)
        return user, await self.credentials.issue_temp(user)

    async def create_with_password(self, data: dict[str, Any], password: str) -> User:
        self.credentials.policy.require(password)
        user = await self._add(data, email_optional=True)
        await self.credentials.set_own(user, password)
        return user

    async def _add(self, data: dict[str, Any], *, email_optional: bool = False) -> User:
        await self._check_quota()
        clean = self._check_profile(data, creating=True, email_optional=email_optional)
        await self._check_unique(account=clean["account"], email=clean["email"])
        dept = await self._check_dept(clean["dept_uuid"])
        user = User(
            **clean,
            status=Status.ACTIVE,
            created_by=self.actor.user_uuid,
            updated_by=self.actor.user_uuid,
        )
        self.session.add(user)
        await self._save()
        await self.guard.check_account(user.uuid)
        record(
            self.session,
            self.actor,
            "user.create",
            "user",
            user.uuid,
            f"{user.name}（{user.account}）",
            dept=dept.name,
        )
        return user

    async def update(
        self, uuid: UUID, data: dict[str, Any], *, version: int | None = None
    ) -> tuple[User, builtins.list[str]]:
        user = human(await self.get(uuid), t("digital.readonly"))
        if version is not None and version != user.version:
            raise Conflict("VERSION_CONFLICT", t("user.changed"))
        clean = self._check_profile(data, creating=False)
        if "email" in clean:
            await self._check_unique(email=clean["email"], exclude=user.uuid)
        changes: dict[str, Any] = {}
        cleared: list[str] = []
        dept_changed = "dept_uuid" in clean and clean["dept_uuid"] != user.dept_uuid
        if dept_changed:
            new_dept = await self._check_dept(clean["dept_uuid"])
            old_dept = await self._check_dept(user.dept_uuid) if user.dept_uuid else None
            changes["dept"] = [old_dept.name if old_dept else None, new_dept.name]
        for key in ("name", "email", "phone"):
            if key in clean and clean[key] != getattr(user, key):
                old, new = getattr(user, key), clean[key]
                if key == "email":
                    old, new = mask_email(old), mask_email(new)
                if key == "phone":
                    old, new = mask_phone(old), mask_phone(new)
                changes[key] = [old, new]
                setattr(user, key, clean[key])
        await self._save()
        if dept_changed:
            async with self.guard.protect():
                user.dept_uuid = clean["dept_uuid"]
                await self.session.flush()
                cleared = await LeaderRule(self.session).clear_invalid()
        if changes:
            user.version += 1
            user.updated_by = self.actor.user_uuid
            record(
                self.session,
                self.actor,
                "user.update",
                "user",
                user.uuid,
                f"{user.name}（{user.account}）",
                changes=changes,
            )
        await self.session.flush()
        return user, cleared

    async def disable(self, uuid: UUID, reason: str | None) -> User:
        if self.actor.user_uuid == uuid:
            raise Conflict("CANNOT_DISABLE_SELF", t("user.cannotDisableSelf"))
        user = await self.get(uuid)
        if user.status == Status.DISABLED:
            return user
        async with self.guard.protect():
            user.status = Status.DISABLED
            user.disabled_at = utcnow()
            user.disabled_by = self.actor.user_uuid
            user.disabled_reason = (reason or "").strip()[:200] or None
            user.version += 1
        await self.revoker.revoke(user.uuid)
        record(
            self.session,
            self.actor,
            "user.disable",
            "user",
            user.uuid,
            f"{user.name}（{user.account}）",
            reason=user.disabled_reason,
        )
        return user

    async def enable(self, uuid: UUID) -> User:
        user = await self.get(uuid)
        if user.status != Status.DISABLED:
            return user
        if not user.is_digital:
            await self._check_quota()
        user.status = Status.ACTIVE
        user.disabled_at = user.disabled_by = user.disabled_reason = None
        user.version += 1
        await self.credentials.lift_lock(user)
        record(
            self.session,
            self.actor,
            "user.enable",
            "user",
            user.uuid,
            f"{user.name}（{user.account}）",
        )
        await self.session.flush()
        return user

    async def reset_password(self, uuid: UUID) -> tuple[User, str, datetime]:
        await self.guard.check_account(uuid)
        return await self.credentials.reset(uuid)

    async def update_self(self, user: User, data: dict[str, Any]) -> User:
        clean = self._check_profile(
            {k: v for k, v in data.items() if k in ("email", "phone")}, creating=False
        )
        clean |= {k: v for k, v in data.items() if k in ("locale", "timezone")}
        if "email" in clean:
            await self._check_unique(email=clean["email"], exclude=user.uuid)
        changes = {}
        for key, val in clean.items():
            if val != getattr(user, key):
                mask = {"email": mask_email, "phone": mask_phone}.get(key, _as_is)
                changes[key] = [mask(getattr(user, key)), mask(val)]
                setattr(user, key, val)
        await self._save()
        if changes:
            user.version += 1
            record(
                self.session,
                Actor.user(user.uuid),
                "user.update_self",
                "user",
                user.uuid,
                f"{user.name}（{user.account}）",
                changes=changes,
            )
        await self.session.flush()
        return user


def _as_is(value: str | None) -> str | None:
    return value


def _account_taken() -> Conflict:
    return Conflict("ACCOUNT_EXISTS", t("account.exists"))


def _email_taken() -> Conflict:
    return Conflict("EMAIL_EXISTS", t("user.emailExists"))
