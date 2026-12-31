from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..common import require_text
from ..db.models import App, Menu, Operation, Role, RoleMenu, RoleOperation, Tenant
from ..errors import Conflict, Forbidden, Invalid, NotFound
from ..i18n import t
from ..kernel.audit import Actor, record
from ..kernel.tenancy import current_tenant, platform_scope
from ..states import MenuType
from .codes import Names, describe, role_code
from .codes import translations as read_translations

__all__ = ["RoleService"]


class RoleService:
    def __init__(self, session: AsyncSession, actor: Actor) -> None:
        self.session = session
        self.actor = actor

    async def of_apps(self, app_uuids: Iterable[UUID]) -> list[Role]:
        return list(
            await self.session.scalars(
                select(Role)
                .where(Role.app_uuid.in_(list(app_uuids)))
                .order_by(Role.is_builtin.desc(), Role.id)
            )
        )

    async def get(self, uuid: UUID) -> Role:
        role = (
            await self.session.execute(select(Role).where(Role.uuid == uuid))
        ).scalar_one_or_none()
        if role is None:
            raise NotFound("ROLE_NOT_FOUND", t("role.notFound"))
        return role

    async def operations(self, role_uuid: UUID) -> list[UUID]:
        return (await self.operations_of([role_uuid]))[role_uuid]

    async def operations_of(self, role_uuids: Iterable[UUID]) -> dict[UUID, list[UUID]]:
        out: dict[UUID, list[UUID]] = {r: [] for r in role_uuids}
        for rid, op_uuid in await self.session.execute(
            select(RoleOperation.role_uuid, RoleOperation.operation_uuid)
            .where(RoleOperation.role_uuid.in_(list(out)))
            .order_by(RoleOperation.id)
        ):
            out[rid].append(op_uuid)
        return out

    async def menus(self, role_uuid: UUID) -> list[UUID]:
        return list(
            await self.session.scalars(
                select(RoleMenu.menu_uuid).where(RoleMenu.role_uuid == role_uuid)
            )
        )

    async def operation_codes(self, role_uuids: Iterable[UUID]) -> dict[UUID, set[str]]:
        ids = list(role_uuids)
        out: dict[UUID, set[str]] = defaultdict(set)
        if ids:
            rows = await self.session.execute(
                select(RoleOperation.role_uuid, Operation.code)
                .join(Operation, Operation.uuid == RoleOperation.operation_uuid)
                .where(RoleOperation.role_uuid.in_(ids))
            )
            for rid, code in rows:
                out[rid].add(code)
        return out

    async def reserved_operations(self, op_uuids: Iterable[UUID]) -> set[UUID]:
        ids = list(op_uuids)
        if not ids:
            return set()
        with platform_scope(self.session):
            rows = await self.session.execute(
                select(RoleOperation.operation_uuid, Role.system_only)
                .join(Role, Role.uuid == RoleOperation.role_uuid)
                .where(RoleOperation.operation_uuid.in_(ids), Role.tenant_uuid.is_(None))
            )
        flags: dict[UUID, set[bool]] = defaultdict(set)
        for op_uuid, system_only in rows:
            flags[op_uuid].add(system_only)
        return {op for op, held in flags.items() if held == {True}}

    async def _is_system(self) -> bool:
        tenant = current_tenant(self.session)
        return tenant is not None and bool(
            await self.session.scalar(select(Tenant.is_system).where(Tenant.uuid == tenant))
        )

    async def offered(self, ops: Sequence[Operation]) -> list[Operation]:
        if self.in_catalog or await self._is_system():
            return list(ops)
        reserved = await self.reserved_operations(o.uuid for o in ops)
        return [o for o in ops if o.uuid not in reserved]

    @property
    def in_catalog(self) -> bool:
        return current_tenant(self.session) is None

    def mutable(self, role: Role) -> Role:
        if role.is_builtin:
            raise Conflict("BUILTIN_READONLY", t("role.builtinReadonly"))
        if role.shared and not self.in_catalog:
            raise Forbidden(
                "SHARED_ROLE_READONLY",
                t("role.sharedReadonly"),
            )
        return role

    async def _app(self, uuid: UUID) -> App:
        app = await self.session.scalar(select(App).where(App.uuid == uuid))
        if app is None:
            raise NotFound("APP_NOT_FOUND", t("app.notFound"))
        return app

    async def create(
        self,
        app_uuid: UUID,
        name: str,
        code: str,
        description: str | None,
        copy_from: UUID | None = None,
        translations: Names | None = None,
        system_only: bool = False,
    ) -> Role:
        app = await self._app(app_uuid)
        name = require_text(name, "name", t("role.name"), 32)
        code = role_code(code)
        shared = self.in_catalog
        tenant_uuid = None if shared else current_tenant(self.session)
        if shared:
            with platform_scope(self.session):
                taken = await self.session.scalar(select(Role.uuid).where(Role.code == code))
        else:
            taken = await self.session.scalar(select(Role.uuid).where(Role.code == code))
        if taken:
            raise Conflict("ROLE_CODE_EXISTS", t("role.codeExists"))
        if await self.session.scalar(
            select(Role.uuid).where(
                Role.app_uuid == app.uuid,
                Role.name == name,
                Role.tenant_uuid.is_(None) if shared else Role.tenant_uuid == tenant_uuid,
            )
        ):
            raise Conflict("ROLE_NAME_EXISTS", t("role.nameExists"))
        src = await self.get(copy_from) if copy_from else None
        if src and src.app_uuid != app.uuid:
            raise Invalid("CROSS_APP_REFERENCE", t("role.copySameApp"))
        role = Role(
            app_uuid=app.uuid,
            tenant_uuid=tenant_uuid,
            code=code,
            name=name,
            description=describe(description),
            translations=read_translations(translations, "name", "description") if shared else None,
            system_only=(shared and system_only) or bool(src and src.system_only),
            created_by=self.actor.user_uuid,
            updated_by=self.actor.user_uuid,
        )
        self.session.add(role)
        await self.session.flush()
        if src:
            for o in await self.operations(src.uuid):
                self.session.add(RoleOperation(role_uuid=role.uuid, operation_uuid=o))
            for m in await self.menus(src.uuid):
                self.session.add(RoleMenu(role_uuid=role.uuid, menu_uuid=m))
        record(
            self.session,
            self.actor,
            "role.copy" if src else "role.create",
            "role",
            role.uuid,
            f"{app.name} · {name}",
            code=code,
            copy_from=src.name if src else None,
        )
        await self.session.flush()
        return role

    async def update(self, uuid: UUID, data: dict[str, Any]) -> Role:
        role = await self.get(uuid)
        self.mutable(role)
        if "name" in data:
            name = require_text(data["name"], "name", t("role.name"), 32)
            if await self.session.scalar(
                select(Role.uuid).where(
                    Role.app_uuid == role.app_uuid, Role.name == name, Role.uuid != role.uuid
                )
            ):
                raise Conflict("ROLE_NAME_EXISTS", t("role.nameExists"))
            role.name = name
        if "description" in data:
            role.description = describe(data["description"])
        if "translations" in data and role.shared:
            role.translations = read_translations(data["translations"], "name", "description")
        if data.get("system_only") is not None and role.shared:
            await self._mark_system_only(role, bool(data["system_only"]))
        role.version += 1
        role.updated_by = self.actor.user_uuid
        record(self.session, self.actor, "role.update", "role", role.uuid, role.name)
        await self.session.flush()
        return role

    async def _mark_system_only(self, role: Role, system_only: bool) -> None:
        if system_only and await self.session.scalar(
            select(App.uuid).where(
                App.tenant_admin_role_uuid == role.uuid, App.system_only.is_(False)
            )
        ):
            raise Conflict("ADMIN_ROLE_FOR_ALL", t("role.adminRoleForAll"))
        role.system_only = system_only

    async def set_operations(self, uuid: UUID, op_uuids: list[UUID]) -> Role:
        role = await self.get(uuid)
        self.mutable(role)
        ops = list(
            await self.session.scalars(select(Operation).where(Operation.uuid.in_(op_uuids)))
        )
        if len(ops) != len(set(op_uuids)) or any(o.app_uuid != role.app_uuid for o in ops):
            raise Invalid("CROSS_APP_REFERENCE", t("role.operationsSameApp"))
        if not role.shared and await self.reserved_operations(op_uuids):
            if not await self._is_system():
                raise Forbidden("SYSTEM_ONLY_OPERATION", t("role.systemOnlyOperation"))
            role.system_only = True
        before = set(await self.operations(role.uuid))
        after = {o.uuid for o in ops}
        await self.session.execute(
            RoleOperation.table().delete().where(RoleOperation.role_uuid == role.uuid)
        )
        for o in after:
            self.session.add(RoleOperation(role_uuid=role.uuid, operation_uuid=o))
        role.version += 1
        record(
            self.session,
            self.actor,
            "role.operations",
            "role",
            role.uuid,
            role.name,
            added=[o.code for o in ops if o.uuid not in before],
            removed=len(before - after),
        )
        await self.session.flush()
        return role

    async def set_menus(self, uuid: UUID, menu_uuids: list[UUID]) -> Role:
        role = await self.get(uuid)
        self.mutable(role)
        menus = list(await self.session.scalars(select(Menu).where(Menu.uuid.in_(menu_uuids))))
        if len(menus) != len(set(menu_uuids)) or any(m.app_uuid != role.app_uuid for m in menus):
            raise Invalid("CROSS_APP_REFERENCE", t("role.menusSameApp"))
        keep = {m.uuid for m in menus if m.type == MenuType.MENU and not m.is_public}
        await self.session.execute(RoleMenu.table().delete().where(RoleMenu.role_uuid == role.uuid))
        for m in keep:
            self.session.add(RoleMenu(role_uuid=role.uuid, menu_uuid=m))
        role.version += 1
        record(
            self.session, self.actor, "role.menus", "role", role.uuid, role.name, menus=len(keep)
        )
        await self.session.flush()
        return role

    async def delete(self, role: Role, impact: Mapping[str, Any]) -> None:
        self.mutable(role)
        await self.session.delete(role)
        await self.session.flush()
        record(self.session, self.actor, "role.delete", "role", role.uuid, role.name, **impact)
