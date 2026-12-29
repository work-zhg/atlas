from __future__ import annotations

import secrets
import string
from typing import Any, TypedDict
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..common import require_text
from ..db.models import App, User
from ..errors import Forbidden, Invalid, NotFound
from ..i18n import t
from ..kernel.audit import Actor, record
from ..states import Status, UserType
from .ports import AppAccess

__all__ = ["DigitalEmployeeService", "digital_view"]

_ACCOUNT_PREFIX = "dw-"
_ALPHABET = string.ascii_lowercase + string.digits
_NAME_MAX = 32


class DigitalEmployeeOut(TypedDict):
    id: str
    user_type: UserType
    account: str
    name: str
    description: str | None
    owner_id: str | None
    source_app: str | None
    external_ref: str | None
    status: Status


def digital_view(u: User, source_app: App | None = None) -> DigitalEmployeeOut:
    return {
        "id": str(u.uuid),
        "user_type": UserType(u.user_type),
        "account": u.account,
        "name": u.name,
        "description": u.description,
        "owner_id": str(u.owner_uuid) if u.owner_uuid else None,
        "source_app": source_app.code if source_app else None,
        "external_ref": u.external_ref,
        "status": Status(u.status),
    }


class DigitalEmployeeService:
    def __init__(self, session: AsyncSession, actor: Actor, access: AppAccess) -> None:
        self.session = session
        self.actor = actor
        self.access = access

    async def get(self, uuid: UUID) -> User:
        u = (
            await self.session.execute(
                select(User).where(User.uuid == uuid, User.user_type == UserType.DIGITAL)
            )
        ).scalar_one_or_none()
        if u is None:
            raise NotFound("DIGITAL_EMPLOYEE_NOT_FOUND", t("digital.notFound"))
        return u

    async def find(self, app: App, external_ref: str) -> User | None:
        return (
            await self.session.execute(
                select(User).where(
                    User.user_type == UserType.DIGITAL,
                    User.source_app_uuid == app.uuid,
                    User.external_ref == external_ref,
                )
            )
        ).scalar_one_or_none()

    async def ensure(
        self,
        app: App,
        *,
        external_ref: str,
        name: str,
        owner_uuid: UUID,
        description: str | None = None,
    ) -> tuple[User, bool]:
        ref = require_text(external_ref, "external_ref", t("digital.externalRef"), 64)
        existing = await self.find(app, ref)
        if existing is not None:
            return existing, False
        owner = await self._owner(app, owner_uuid)
        user = User(
            account=await self._new_account(),
            name=_name(name),
            user_type=UserType.DIGITAL,
            owner_uuid=owner.uuid,
            source_app_uuid=app.uuid,
            external_ref=ref,
            description=_description(description),
            status=Status.ACTIVE,
        )
        self.session.add(user)
        await self.session.flush()
        record(
            self.session,
            self.actor,
            "digital.create",
            "user",
            user.uuid,
            f"{user.name}（{user.account}）",
            app=app.name,
            external_ref=ref,
            owner=owner.name,
        )
        return user, True

    async def update(
        self,
        app: App,
        uuid: UUID,
        *,
        name: str | None = None,
        description: str | None = None,
        owner_uuid: UUID | None = None,
    ) -> User:
        user = await self._own(app, uuid)
        changes: dict[str, list[Any]] = {}
        if name is not None and _name(name) != user.name:
            changes["name"] = [user.name, _name(name)]
            user.name = _name(name)
        if description is not None and _description(description) != user.description:
            changes["description"] = [user.description, _description(description)]
            user.description = _description(description)
        if owner_uuid is not None and owner_uuid != user.owner_uuid:
            owner = await self._owner(app, owner_uuid)
            changes["owner"] = [str(user.owner_uuid), str(owner.uuid)]
            user.owner_uuid = owner.uuid
        if changes:
            user.version += 1
            record(
                self.session,
                self.actor,
                "digital.update",
                "user",
                user.uuid,
                f"{user.name}（{user.account}）",
                changes=changes,
            )
        await self.session.flush()
        return user

    async def set_status(self, app: App, uuid: UUID, status: str) -> User:
        user = await self._own(app, uuid)
        if user.status == status:
            return user
        user.status = status
        user.version += 1
        record(
            self.session,
            self.actor,
            "digital.disable" if status == Status.DISABLED else "digital.enable",
            "user",
            user.uuid,
            f"{user.name}（{user.account}）",
        )
        await self.session.flush()
        return user

    async def _own(self, app: App, uuid: UUID) -> User:
        user = await self.get(uuid)
        if user.source_app_uuid != app.uuid:
            raise Forbidden("NOT_SOURCE_APP", t("digital.notSourceApp"))
        return user

    async def _owner(self, app: App, owner_uuid: UUID) -> User:
        owner = (
            await self.session.execute(select(User).where(User.uuid == owner_uuid))
        ).scalar_one_or_none()
        if owner is None:
            raise Invalid("OWNER_NOT_FOUND", t("digital.ownerNotFound"), field="owner_id")
        if owner.is_digital:
            raise Invalid("OWNER_NOT_HUMAN", t("digital.ownerNotHuman"), field="owner_id")
        if owner.status == Status.DISABLED:
            raise Invalid("OWNER_DISABLED", t("digital.ownerDisabled"), field="owner_id")
        if not await self.access.can_use(owner, app):
            raise Invalid("OWNER_OUT_OF_SCOPE", t("digital.ownerOutOfScope"), field="owner_id")
        return owner

    async def _new_account(self) -> str:
        for _ in range(8):
            account = _ACCOUNT_PREFIX + "".join(secrets.choice(_ALPHABET) for _ in range(10))
            if not await self.session.scalar(select(User.uuid).where(User.account == account)):
                return account
        raise RuntimeError("生成数字员工账号连续冲突")


def _name(raw: str | None) -> str:
    v = (raw or "").strip()
    if not v:
        raise Invalid("VALIDATION_FAILED", t("form.enterName"), field="name")
    return v[:_NAME_MAX]


def _description(raw: str | None) -> str | None:
    return (raw or "").strip()[:200] or None
