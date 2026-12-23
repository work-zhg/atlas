"""角色：一组操作码和菜单（租户设计 §04）。

★ 两级：没有租户上下文（运营接口）建的是应用内置角色，所有租户共用；租户里建的只属于自己，
  内置的租户改不了（可以复制）。内置应用（用户中心）自己的角色锁定，随版本发布。
★ 角色被授给了谁由入口向角色授权问（authz/），这里不认识人和部门。
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..common import require_text
from ..db.models import App, Menu, Operation, Role, RoleMenu, RoleOperation
from ..errors import Conflict, Forbidden, Invalid, NotFound
from ..kernel.audit import Actor, record
from ..kernel.tenancy import current_tenant, platform_scope
from ..states import MenuType
from .codes import describe, role_code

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
            raise NotFound("ROLE_NOT_FOUND", "角色不存在")
        return role

    async def operations(self, role_uuid: UUID) -> list[UUID]:
        return (await self.operations_of([role_uuid]))[role_uuid]

    async def operations_of(self, role_uuids: Iterable[UUID]) -> dict[UUID, list[UUID]]:
        """{角色: 它的操作}；每个角色都在结果里。"""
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
        """{角色: 它的操作码}；没有操作的角色也能取到空集合。"""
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

    @property
    def in_catalog(self) -> bool:
        """没有租户上下文 = 运营接口在维护应用目录：建的、改的是应用内置角色。"""
        return current_tenant(self.session) is None

    def mutable(self, role: Role) -> Role:
        if role.is_builtin:
            raise Conflict("BUILTIN_READONLY", "内置角色不能修改")
        if role.shared and not self.in_catalog:
            raise Forbidden(
                "SHARED_ROLE_READONLY", "应用内置角色由运营中心维护，可以复制为本租户的角色后再修改"
            )
        return role

    async def _app(self, uuid: UUID) -> App:
        app = await self.session.scalar(select(App).where(App.uuid == uuid))
        if app is None:
            raise NotFound("APP_NOT_FOUND", "应用不存在")
        return app

    async def create(
        self,
        app_uuid: UUID,
        name: str,
        code: str,
        description: str | None,
        copy_from: UUID | None = None,
    ) -> Role:
        app = await self._app(app_uuid)
        name = require_text(name, "name", "角色名称", 32)
        code = role_code(code)
        # 运营接口建的是应用内置角色（所有租户共用）；租户里建的只属于自己
        shared = self.in_catalog
        tenant_uuid = None if shared else current_tenant(self.session)
        if shared:
            # 共用角色的编码不能与任何租户的角色冲突（否则那个租户里会出现两个同编码角色）
            with platform_scope(self.session):
                taken = await self.session.scalar(select(Role.uuid).where(Role.code == code))
        else:
            taken = await self.session.scalar(select(Role.uuid).where(Role.code == code))
        if taken:
            raise Conflict("ROLE_CODE_EXISTS", "角色编码已存在")
        if await self.session.scalar(
            select(Role.uuid).where(
                Role.app_uuid == app.uuid,
                Role.name == name,
                Role.tenant_uuid.is_(None) if shared else Role.tenant_uuid == tenant_uuid,
            )
        ):
            raise Conflict("ROLE_NAME_EXISTS", "同一应用下已有同名角色")
        src = await self.get(copy_from) if copy_from else None
        if src and src.app_uuid != app.uuid:
            raise Invalid("CROSS_APP_REFERENCE", "只能复制本应用的角色")
        role = Role(
            app_uuid=app.uuid,
            tenant_uuid=tenant_uuid,
            code=code,
            name=name,
            description=describe(description),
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
            name = require_text(data["name"], "name", "角色名称", 32)
            if await self.session.scalar(
                select(Role.uuid).where(
                    Role.app_uuid == role.app_uuid, Role.name == name, Role.uuid != role.uuid
                )
            ):
                raise Conflict("ROLE_NAME_EXISTS", "同一应用下已有同名角色")
            role.name = name
        if "description" in data:
            role.description = describe(data["description"])
        role.version += 1
        role.updated_by = self.actor.user_uuid
        record(self.session, self.actor, "role.update", "role", role.uuid, role.name)
        await self.session.flush()
        return role

    async def set_operations(self, uuid: UUID, op_uuids: list[UUID]) -> Role:
        role = await self.get(uuid)
        self.mutable(role)
        ops = list(
            await self.session.scalars(select(Operation).where(Operation.uuid.in_(op_uuids)))
        )
        if len(ops) != len(set(op_uuids)) or any(o.app_uuid != role.app_uuid for o in ops):
            raise Invalid("CROSS_APP_REFERENCE", "只能勾选本应用的操作")
        before = set(await self.operations(role.uuid))
        after = {o.uuid for o in ops}
        await self.session.execute(
            RoleOperation.__table__.delete().where(RoleOperation.role_uuid == role.uuid)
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
            raise Invalid("CROSS_APP_REFERENCE", "只能勾选本应用的菜单")
        # 只存菜单；目录可见性由子菜单推导；公共菜单无需绑定
        keep = {m.uuid for m in menus if m.type == MenuType.MENU and not m.is_public}
        await self.session.execute(
            RoleMenu.__table__.delete().where(RoleMenu.role_uuid == role.uuid)
        )
        for m in keep:
            self.session.add(RoleMenu(role_uuid=role.uuid, menu_uuid=m))
        role.version += 1
        record(
            self.session, self.actor, "role.menus", "role", role.uuid, role.name, menus=len(keep)
        )
        await self.session.flush()
        return role

    async def delete(self, role: Role, impact: dict[str, Any]) -> None:
        """impact：影响面，由入口向角色授权问来，写进审计。

        授权与岗位默认角色由外键 ON DELETE CASCADE 一并清理。
        """
        self.mutable(role)
        await self.session.delete(role)
        await self.session.flush()
        record(self.session, self.actor, "role.delete", "role", role.uuid, role.name, **impact)
