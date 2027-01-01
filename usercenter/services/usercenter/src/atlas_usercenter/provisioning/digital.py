from __future__ import annotations

from collections import defaultdict
from collections.abc import Collection, Sequence
from typing import TypedDict
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..dataperm.level import GrantLevel, Level, grant_level
from ..dataperm.owner_rule import OwnerRule
from ..db.models import (
    App,
    DataAcl,
    DataObject,
    DataType,
    DataTypeAcl,
    GitAccount,
    Grant,
    Position,
    Role,
    User,
)
from ..errors import NotFound
from ..i18n import t
from ..kernel.audit import Actor, record
from ..kernel.tenancy import platform_scope, set_tenant
from ..states import Status, UserType

__all__ = [
    "CreatedDigital",
    "DigitalGrants",
    "DigitalRetirement",
    "HeldData",
]


class CreatedDigital(TypedDict):
    """本应用建过的一个数字员工，不管哪家企业、停没停用。"""

    id: str
    tenant_id: str
    external_ref: str | None
    name: str
    status: Status


class HeldData(TypedDict):
    app: str
    data_code: str
    data_id: str
    data_name: str | None
    permission: GrantLevel


class DigitalGrants(TypedDict):
    """直接授给一个数字员工的全部权限，别的应用授的也在里面。"""

    data: list[HeldData]
    roles: list[str]


class DigitalRetirement:
    def __init__(self, session: AsyncSession, app: App) -> None:
        self.session = session
        self.app = app

    async def created(self, *, after: UUID | None, size: int) -> list[CreatedDigital]:
        stmt = select(User).where(
            User.user_type == UserType.DIGITAL, User.source_app_uuid == self.app.uuid
        )
        if after is not None:
            stmt = stmt.where(User.uuid > after)
        with platform_scope(self.session):
            rows = await self.session.scalars(stmt.order_by(User.uuid).limit(size))
        return [
            {
                "id": str(u.uuid),
                "tenant_id": str(u.tenant_uuid),
                "external_ref": u.external_ref,
                "name": u.name,
                "status": Status(u.status),
            }
            for u in rows
        ]

    async def granted(self, uuids: Collection[UUID]) -> dict[str, DigitalGrants]:
        with platform_scope(self.session):
            mine = set(
                await self.session.scalars(
                    select(User.uuid).where(
                        User.uuid.in_(list(uuids)),
                        User.user_type == UserType.DIGITAL,
                        User.source_app_uuid == self.app.uuid,
                    )
                )
            )
            data = await self._data(mine)
            roles = await self._roles(mine)
        return {str(u): {"data": data[u], "roles": sorted(roles[u])} for u in sorted(mine)}

    async def _data(self, uuids: Collection[UUID]) -> dict[UUID, list[HeldData]]:
        out: dict[UUID, list[HeldData]] = defaultdict(list)
        if not uuids:
            return out
        rows = await self.session.execute(
            select(DataAcl.user_uuid, DataAcl.level, DataObject, DataType.code, App.code)
            .join(DataObject, DataObject.uuid == DataAcl.data_object_uuid)
            .join(DataType, DataType.uuid == DataObject.data_type_uuid)
            .join(App, App.uuid == DataType.app_uuid)
            .where(DataAcl.user_uuid.in_(list(uuids)))
            .order_by(DataType.code, DataObject.data_id)
        )
        for user_uuid, level, obj, data_code, app_code in rows:
            out[user_uuid].append(
                {
                    "app": app_code,
                    "data_code": data_code,
                    "data_id": obj.data_id,
                    "data_name": obj.data_name,
                    "permission": grant_level(level),
                }
            )
        return out

    async def _roles(self, uuids: Collection[UUID]) -> dict[UUID, set[str]]:
        out: dict[UUID, set[str]] = defaultdict(set)
        if not uuids:
            return out
        rows = await self.session.execute(
            select(Grant.user_uuid, Role, Position.name)
            .outerjoin(Role, Role.uuid == Grant.role_uuid)
            .outerjoin(Position, Position.uuid == Grant.position_uuid)
            .where(Grant.user_uuid.in_(list(uuids)))
        )
        for user_uuid, role, position in rows:
            out[user_uuid].add(role.said("name") if role is not None else position)
        return out

    async def retire(self, uuid: UUID) -> bool:
        with platform_scope(self.session):
            user = await self.session.scalar(
                select(User)
                .where(
                    User.uuid == uuid,
                    User.user_type == UserType.DIGITAL,
                    User.source_app_uuid == self.app.uuid,
                )
                .with_for_update()
            )
        if user is None:
            raise NotFound("DIGITAL_EMPLOYEE_NOT_FOUND", t("digital.notFound"))
        set_tenant(self.session, user.tenant_uuid)
        if user.status != Status.DISABLED:
            user.status = Status.DISABLED
            user.version += 1
            self._record("digital.disable", user)
            await self.session.flush()
        if not await self._git_closed(user):
            return False
        owned = await self._owned(user)
        for table in (Grant, DataAcl, DataTypeAcl):
            await self.session.execute(delete(table).where(table.user_uuid == user.uuid))
        if owned:
            await OwnerRule(self.session).assert_owned(*owned)
        self._record("digital.retire", user)
        await self.session.delete(user)
        await self.session.flush()
        return True

    async def _git_closed(self, user: User) -> bool:
        account = await self.session.scalar(
            select(GitAccount).where(GitAccount.user_uuid == user.uuid)
        )
        return account is None or account.status == Status.DISABLED

    async def _owned(self, user: User) -> Sequence[UUID]:
        rows = await self.session.scalars(
            select(DataAcl.data_object_uuid).where(
                DataAcl.user_uuid == user.uuid, DataAcl.level == Level.OWNER
            )
        )
        return rows.all()

    def _record(self, action: str, user: User) -> None:
        record(
            self.session,
            Actor.app(self.app.uuid),
            action,
            "user",
            user.uuid,
            f"{user.name}（{user.account}）",
            app=self.app.name,
            external_ref=user.external_ref,
        )
