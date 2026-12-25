"""用户管理（用户设计）。

账号不可改、用户不物理删除；临时密码只在响应里出现一次；停用即作废登录会话；密码在 credentials.py；
岗位与角色不是用户属性（权限管理授予）；直属上级由组织计算。
"""

from __future__ import annotations

import builtins
from dataclasses import dataclass
from datetime import datetime
from typing import Any, TypedDict
from uuid import UUID

from atlas_base import utcnow
from sqlalchemy import and_, case, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..common import ACCOUNT_RE, EMAIL_RE, PHONE_RE, Page, require_text
from ..db.models import Credential, Dept, User
from ..errors import Conflict, Invalid, NotFound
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
    """一页人。"""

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

    # ───────────────────────────── 读取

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
        """人和数字员工分开列（数字员工不进组织树，管理台单独一个入口）。"""
        st = self._status_expr().label("display_status")
        base = (
            select(User, Credential, st)
            .outerjoin(Credential, Credential.user_uuid == User.uuid)
            .where(User.user_type == user_type)
        )
        if dept_uuid is not None:
            path = await self.session.scalar(select(Dept.path).where(Dept.uuid == dept_uuid))
            if path is None:
                raise NotFound("DEPT_NOT_FOUND", "部门不存在")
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

    # ───────────────────────────── 校验

    def _check_profile(
        self, data: dict[str, Any], *, creating: bool, email_optional: bool = False
    ) -> dict[str, Any]:
        """email_optional：建人时可以不填邮箱（自己设了密码的首个管理员，见 create）。"""
        out: dict[str, Any] = {}
        if creating or "name" in data:
            out["name"] = require_text(data.get("name"), "name", "姓名", 32)
        if creating:
            account = (data.get("account") or "").strip()
            if not ACCOUNT_RE.match(account):
                raise Invalid(
                    "VALIDATION_FAILED",
                    "账号格式不正确：小写字母、数字、点、下划线，3–32 位",
                    field="account",
                )
            out["account"] = account
        if creating and email_optional and not (data.get("email") or "").strip():
            out["email"] = None
        elif creating or "email" in data:
            email = (data.get("email") or "").strip().lower()
            if not EMAIL_RE.match(email) or len(email) > 128:
                raise Invalid("VALIDATION_FAILED", "邮箱格式不正确", field="email")
            out["email"] = email
        if "phone" in data:
            phone = (data.get("phone") or "").strip() or None
            if phone and not PHONE_RE.match(phone):
                raise Invalid("VALIDATION_FAILED", "手机格式不正确（11 位手机号）", field="phone")
            out["phone"] = phone
        if creating or "dept_uuid" in data:
            if not data.get("dept_uuid"):
                raise Invalid("VALIDATION_FAILED", "请选择部门", field="dept_id")
            out["dept_uuid"] = data["dept_uuid"]
        return out

    async def _check_unique(
        self, *, account: str | None = None, email: str | None = None, exclude: UUID | None = None
    ) -> None:
        if account and await self.session.scalar(select(User.uuid).where(User.account == account)):
            raise Conflict("ACCOUNT_EXISTS", "账号已存在")
        if email:
            stmt = select(User.uuid).where(User.email == email)
            if exclude:
                stmt = stmt.where(User.uuid != exclude)
            if await self.session.scalar(stmt):
                raise Conflict("EMAIL_EXISTS", "邮箱已被其他用户使用")

    async def _check_dept(self, dept_uuid: UUID) -> Dept:
        dept = (
            await self.session.execute(select(Dept).where(Dept.uuid == dept_uuid))
        ).scalar_one_or_none()
        if dept is None:
            raise Invalid("DEPT_NOT_FOUND", "部门不存在", field="dept_id")
        return dept

    # ───────────────────────────── 写操作

    async def _check_quota(self) -> None:
        """租户人员配额（未停用的人；数字员工不计）。空 = 不限（租户设计 §14）。"""
        tid = current_tenant(self.session)
        if tid is None:
            return
        quota = (await get_tenant(self.session, tid)).max_users
        if quota is None:
            return
        active = await self.session.scalar(
            select(func.count())
            .select_from(User)
            .where(User.status == Status.ACTIVE, User.user_type == UserType.HUMAN)
        )
        if int(active or 0) >= quota:
            raise Conflict("TENANT_QUOTA_EXCEEDED", f"已达到租户人员上限（{quota} 人）")

    async def create(self, data: dict[str, Any]) -> tuple[User, str]:
        """建人，给一个临时密码（只在这次返回）：第一次登录要改成自己的。"""
        user = await self._add(data)
        return user, await self.credentials.issue_temp(user)

    async def create_with_password(self, data: dict[str, Any], password: str) -> User:
        """建一个自己设了密码的人（自助注册的首个管理员，c4-model/opscenter/design-tenant-signup.html）：
        密码按规则查，不合规拒绝；登录时不要求改密，建好就算激活；可以不填邮箱（他除了注册表单，和平台
        没有别的联系方式）。"""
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
        await self.session.flush()
        # ★ 建在「超级管理员」授给了的部门里，他一建好就是超级管理员，临时密码又在建人的人手里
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
        user = human(await self.get(uuid), "数字员工的资料由来源应用维护")
        if version is not None and version != user.version:
            raise Conflict("VERSION_CONFLICT", "该用户已被他人修改，请刷新后重试")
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
        if dept_changed:
            # 调部门会改变继承的授权：经过超级管理员保护；负责人脱离子树的自动清空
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
            raise Conflict("CANNOT_DISABLE_SELF", "不能停用自己")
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
        """→ (他, 临时密码, 几时过期)。

        ★ 拿到临时密码就能以他的身份登录，所以超级管理员的密码只有超级管理员能重置。
        """
        await self.guard.check_account(uuid)
        return await self.credentials.reset(uuid)

    # ───────────────────────────── 个人中心

    async def update_self(self, user: User, data: dict[str, Any]) -> User:
        clean = self._check_profile(
            {k: v for k, v in data.items() if k in ("email", "phone")}, creating=False
        )
        if "email" in clean:
            await self._check_unique(email=clean["email"], exclude=user.uuid)
        changes = {}
        for key, val in clean.items():
            if val != getattr(user, key):
                mask = mask_email if key == "email" else mask_phone
                changes[key] = [mask(getattr(user, key)), mask(val)]
                setattr(user, key, val)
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
