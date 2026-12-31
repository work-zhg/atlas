from __future__ import annotations

import builtins
from collections import defaultdict
from collections.abc import Iterable, Sequence
from typing import Any, TypedDict
from uuid import UUID

from atlas_base import utcnow
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..common import require_text
from ..db.models import (
    App,
    DataType,
    Menu,
    Operation,
    Role,
    RoleMenu,
    RoleOperation,
)
from ..errors import Conflict, Invalid, NotFound
from ..i18n import t
from ..kernel.audit import Actor, record
from ..security import hash_token, new_app_key, new_secret
from ..states import MenuType, Status
from . import codes
from .codes import (
    MENU_CODE_RE,
    MENU_PATH_RE,
    app_code,
    data_code,
    describe,
    op_code,
    op_text,
)
from .platform import PLATFORM_APPS
from .type_access import TypeAccess

__all__ = ["AppCatalog"]

MENU_MAX_DEPTH = 3


class AppCounts(TypedDict):
    operations: int
    menus: int
    roles: int
    data_types: int


class RolesAffectedOut(TypedDict):
    roles: list[str]


class AppCatalog:
    def __init__(self, session: AsyncSession, actor: Actor) -> None:
        self.session = session
        self.actor = actor

    async def get(self, uuid: UUID) -> App:
        app = (await self.session.execute(select(App).where(App.uuid == uuid))).scalar_one_or_none()
        if app is None:
            raise NotFound("APP_NOT_FOUND", t("app.notFound"))
        return app

    async def list(self) -> list[App]:
        return list(await self.session.scalars(select(App).order_by(App.is_builtin.desc(), App.id)))

    async def by_ids(self, uuids: Iterable[UUID]) -> dict[UUID, App]:
        ids = set(uuids)
        if not ids:
            return {}
        rows = await self.session.scalars(select(App).where(App.uuid.in_(ids)))
        return {a.uuid: a for a in rows}

    async def external(self, *, active_only: bool = False) -> builtins.list[App]:
        stmt = select(App).where(App.is_builtin.is_(False)).order_by(App.id)
        if active_only:
            stmt = stmt.where(App.status == Status.ACTIVE)
        return list(await self.session.scalars(stmt))

    async def counts(self, app_uuids: Iterable[UUID]) -> dict[UUID, AppCounts]:
        ids = list(app_uuids)

        async def by_app(app_uuid: Any, *where: Any) -> dict[UUID, int]:
            rows = await self.session.execute(
                select(app_uuid, func.count()).where(app_uuid.in_(ids), *where).group_by(app_uuid)
            )
            return dict(rows.tuples().all())

        operations = await by_app(Operation.app_uuid)
        menus = await by_app(Menu.app_uuid, Menu.type == MenuType.MENU)
        roles = await by_app(Role.app_uuid)
        data_types = await by_app(DataType.app_uuid)
        return {
            a: {
                "operations": operations.get(a, 0),
                "menus": menus.get(a, 0),
                "roles": roles.get(a, 0),
                "data_types": data_types.get(a, 0),
            }
            for a in ids
        }

    async def counts_of(self, app_uuid: UUID) -> AppCounts:
        return (await self.counts([app_uuid]))[app_uuid]

    @staticmethod
    def mutable(app: App) -> None:
        if app.is_builtin:
            raise Conflict("BUILTIN_READONLY", t("app.builtinReadonly"))

    @staticmethod
    def keep(app: App, what: str) -> None:
        if app.code in PLATFORM_APPS:
            raise Conflict(
                "PLATFORM_APP_READONLY",
                t(
                    "app.platformCannot",
                    app_name=app.name,
                    what=what,
                ),
            )

    async def _check_code(self, code: str | None, app_uuid: UUID | None = None) -> str | None:
        code = app_code(code)
        if code is None:
            return None
        stmt = select(App.uuid).where(App.code == code)
        if app_uuid is not None:
            stmt = stmt.where(App.uuid != app_uuid)
        if await self.session.scalar(stmt):
            raise Conflict("APP_CODE_EXISTS", t("app.codeExists"))
        return code

    async def create(
        self,
        name: str,
        description: str | None,
        icon: str | None,
        code: str | None = None,
        home_url: str | None = None,
        system_only: bool = False,
        translations: codes.Names | None = None,
    ) -> tuple[App, str]:
        name = require_text(name, "name", t("app.name"), 50)
        if await self.session.scalar(select(App.uuid).where(App.name == name)):
            raise Conflict("APP_NAME_EXISTS", t("app.nameExists"))
        code = await self._check_code(code)
        home_url = codes.home_url(home_url)
        secret = new_secret()
        app = App(
            name=name,
            code=code,
            home_url=home_url,
            system_only=system_only,
            description=describe(description),
            icon=(icon or "").strip()[:16] or "🧱",
            translations=codes.translations(translations, "name", "description"),
            app_key=new_app_key(),
            secret_hash=hash_token(secret),
            secret_tail=secret[-4:],
            secret_rotated_at=utcnow(),
            created_by=self.actor.user_uuid,
            updated_by=self.actor.user_uuid,
        )
        self.session.add(app)
        await self.session.flush()
        record(self.session, self.actor, "app.create", "app", app.uuid, name)
        return app, secret

    async def update(self, uuid: UUID, data: dict[str, Any], version: int | None = None) -> App:
        app = await self.get(uuid)
        self.mutable(app)
        if version is not None and version != app.version:
            raise Conflict("VERSION_CONFLICT", t("app.changed"))
        changes: dict[str, Any] = {}
        if "name" in data:
            name = require_text(data["name"], "name", t("app.name"), 50)
            if name != app.name:
                if await self.session.scalar(
                    select(App.uuid).where(App.name == name, App.uuid != app.uuid)
                ):
                    raise Conflict("APP_NAME_EXISTS", t("app.nameExists"))
                changes["name"] = [app.name, name]
                app.name = name
        if "code" in data:
            code = await self._check_code(data["code"], app.uuid)
            if code != app.code:
                self.keep(app, t("app.actionChangeCode"))
                changes["code"] = [app.code, code]
                app.code = code
        if "home_url" in data:
            home_url = codes.home_url(data["home_url"])
            if home_url != app.home_url:
                changes["home_url"] = [app.home_url, home_url]
                app.home_url = home_url
        for key, limit in (("description", 200), ("icon", 16)):
            if key in data:
                val = (data[key] or "").strip()[:limit] or None
                if val != getattr(app, key):
                    changes[key] = [getattr(app, key), val]
                    setattr(app, key, val)
        if "translations" in data:
            said = codes.translations(data["translations"], "name", "description")
            if said != app.translations:
                changes["translations"] = [app.translations, said]
                app.translations = said
        if data.get("system_only") is not None and bool(data["system_only"]) != app.system_only:
            changes["system_only"] = [app.system_only, bool(data["system_only"])]
            app.system_only = bool(data["system_only"])
        if "tenant_admin_role_id" in data:
            role_uuid = await self._check_admin_role(app, data["tenant_admin_role_id"])
            if role_uuid != app.tenant_admin_role_uuid:
                changes["tenant_admin_role"] = [
                    str(app.tenant_admin_role_uuid) if app.tenant_admin_role_uuid else None,
                    str(role_uuid) if role_uuid else None,
                ]
                app.tenant_admin_role_uuid = role_uuid
        if changes:
            app.version += 1
            app.updated_by = self.actor.user_uuid
            record(
                self.session, self.actor, "app.update", "app", app.uuid, app.name, changes=changes
            )
        await self.session.flush()
        return app

    async def _check_admin_role(self, app: App, role_uuid: UUID | None) -> UUID | None:
        if role_uuid is None:
            return None
        ok = await self.session.scalar(
            select(Role.uuid).where(
                Role.uuid == role_uuid,
                Role.app_uuid == app.uuid,
                Role.tenant_uuid.is_(None),
                Role.system_only.in_((False, app.system_only)),
            )
        )
        if ok is None:
            raise Invalid(
                "ROLE_NOT_FOUND",
                t("app.adminRoleInvalid"),
                field="tenant_admin_role_id",
            )
        return role_uuid

    async def set_status(self, uuid: UUID, active: bool) -> App:
        app = await self.get(uuid)
        if app.is_builtin:
            raise Conflict("BUILTIN_READONLY", t("app.builtinCannotDisable"))
        if not active:
            self.keep(app, t("app.actionDisable"))
        status = Status.ACTIVE if active else Status.DISABLED
        if app.status != status:
            app.status = status
            app.version += 1
            record(
                self.session,
                self.actor,
                "app.enable" if active else "app.disable",
                "app",
                app.uuid,
                app.name,
            )
        await self.session.flush()
        return app

    async def rotate_secret(self, uuid: UUID) -> tuple[App, str]:
        app = await self.get(uuid)
        self.mutable(app)
        self.keep(app, t("app.actionResetSecret"))
        secret = new_secret()
        app.secret_hash = hash_token(secret)
        app.secret_tail = secret[-4:]
        app.secret_rotated_at = utcnow()
        app.version += 1
        record(
            self.session,
            self.actor,
            "app.rotate_secret",
            "app",
            app.uuid,
            app.name,
            tail=app.secret_tail,
        )
        await self.session.flush()
        return app, secret

    async def operations(self, app_uuid: UUID) -> builtins.list[Operation]:
        return list(
            await self.session.scalars(
                select(Operation)
                .where(Operation.app_uuid == app_uuid)
                .order_by(Operation.sort, Operation.id)
            )
        )

    async def op_roles(self, op_uuids: Iterable[UUID]) -> dict[UUID, builtins.list[str]]:
        out: dict[UUID, list[str]] = defaultdict(list)
        for op_uuid, role in await self.session.execute(
            select(RoleOperation.operation_uuid, Role)
            .join(Role, Role.uuid == RoleOperation.role_uuid)
            .where(RoleOperation.operation_uuid.in_(list(op_uuids)))
            .order_by(RoleOperation.id)
        ):
            out[op_uuid].append(role.said("name"))
        return out

    async def _op(self, uuid: UUID) -> Operation:
        op = (
            await self.session.execute(select(Operation).where(Operation.uuid == uuid))
        ).scalar_one_or_none()
        if op is None:
            raise NotFound("OPERATION_NOT_FOUND", t("operation.notFound"))
        return op

    async def create_operation(
        self,
        app_uuid: UUID,
        module: str,
        code: str,
        name: str,
        translations: codes.Names | None = None,
    ) -> Operation:
        app = await self.get(app_uuid)
        self.mutable(app)
        module, name = op_text(module, name)
        code = op_code(code)
        if await self.session.scalar(
            select(Operation.uuid).where(Operation.app_uuid == app.uuid, Operation.code == code)
        ):
            raise Conflict("OP_CODE_EXISTS", t("operation.codeExists"))
        sort = await self.session.scalar(
            select(func.coalesce(func.max(Operation.sort), 0) + 1).where(
                Operation.app_uuid == app.uuid
            )
        )
        op = Operation(
            app_uuid=app.uuid,
            module=module,
            code=code,
            name=name,
            sort=sort,
            translations=codes.translations(translations, "module", "name"),
        )
        self.session.add(op)
        await self.session.flush()
        record(
            self.session,
            self.actor,
            "operation.create",
            "operation",
            op.uuid,
            f"{app.name} · {code}",
        )
        return op

    async def update_operation(self, uuid: UUID, data: dict[str, Any]) -> Operation:
        op = await self._op(uuid)
        self.mutable(await self.get(op.app_uuid))
        if "module" in data:
            op.module = require_text(data["module"], "module", t("operation.module"), 32)
        if "name" in data:
            op.name = require_text(data["name"], "name", t("operation.name"), 64)
        if "translations" in data:
            op.translations = codes.translations(data["translations"], "module", "name")
        record(self.session, self.actor, "operation.update", "operation", op.uuid, op.code)
        await self.session.flush()
        return op

    async def delete_operation(self, uuid: UUID, dry_run: bool = False) -> RolesAffectedOut:
        op = await self._op(uuid)
        app = await self.get(op.app_uuid)
        self.mutable(app)
        self.keep(app, t("app.actionDeleteOperation"))
        roles = (await self.op_roles([op.uuid])).get(op.uuid, [])
        if not dry_run:
            await self.session.delete(op)
            await self.session.flush()
            record(
                self.session,
                self.actor,
                "operation.delete",
                "operation",
                op.uuid,
                f"{app.name} · {op.code}",
                roles=roles,
            )
        return {"roles": roles}

    async def menus(self, app_uuid: UUID) -> builtins.list[Menu]:
        return list(
            await self.session.scalars(
                select(Menu).where(Menu.app_uuid == app_uuid).order_by(Menu.sort, Menu.id)
            )
        )

    async def menu_role_counts(self, app_uuid: UUID) -> dict[UUID, int]:
        rows = await self.session.execute(
            select(RoleMenu.menu_uuid, func.count())
            .join(Menu, Menu.uuid == RoleMenu.menu_uuid)
            .where(Menu.app_uuid == app_uuid)
            .group_by(RoleMenu.menu_uuid)
        )
        return dict(rows.tuples().all())

    async def _menu(self, uuid: UUID) -> Menu:
        m = (await self.session.execute(select(Menu).where(Menu.uuid == uuid))).scalar_one_or_none()
        if m is None:
            raise NotFound("MENU_NOT_FOUND", t("menu.notFound"))
        return m

    async def _check_menu_parent(
        self, app_uuid: UUID, parent_uuid: UUID | None, self_uuid: UUID | None = None
    ) -> None:
        if parent_uuid is None:
            return
        parent = await self._menu(parent_uuid)
        if parent.app_uuid != app_uuid or parent.type != MenuType.DIR:
            raise Invalid("MENU_PARENT_INVALID", t("menu.parentInvalid"))
        rows = await self.session.execute(
            select(Menu.uuid, Menu.parent_uuid).where(Menu.app_uuid == app_uuid)
        )
        parents: dict[UUID, UUID | None] = dict(rows.tuples().all())
        depth = 0
        cur: UUID | None = parent_uuid
        while cur is not None:
            if cur == self_uuid:
                raise Invalid("MENU_PARENT_INVALID", t("menu.parentIsSelf"))
            depth += 1
            cur = parents.get(cur)
        if depth + 1 > MENU_MAX_DEPTH:
            raise Invalid(
                "MENU_DEPTH_EXCEEDED",
                t("menu.tooDeep", menu_max_depth=MENU_MAX_DEPTH),
            )

    def _check_menu_fields(self, type_: str, data: dict[str, Any]) -> dict[str, Any]:
        out: dict[str, Any] = {}
        if "name" in data:
            out["name"] = require_text(data["name"], "name", t("catalog.name"), 32)
        if "icon" in data:
            out["icon"] = (data["icon"] or "").strip()[:16] or None
        if "translations" in data:
            out["translations"] = codes.translations(data["translations"], "name")
        if type_ == "menu":
            if "path" in data:
                path = (data["path"] or "").strip()
                if not MENU_PATH_RE.match(path) or len(path) > 200:
                    raise Invalid("VALIDATION_FAILED", t("menu.pathFormat"), field="path")
                out["path"] = path
            if "is_public" in data:
                out["is_public"] = bool(data["is_public"])
        return out

    async def _check_menu_path(
        self, app_uuid: UUID, path: str | None, exclude: UUID | None = None
    ) -> None:
        if path is None:
            return
        stmt = select(Menu.uuid).where(Menu.app_uuid == app_uuid, Menu.path == path)
        if exclude:
            stmt = stmt.where(Menu.uuid != exclude)
        if await self.session.scalar(stmt):
            raise Conflict("MENU_PATH_EXISTS", t("menu.pathExists"))

    async def create_menu(self, app_uuid: UUID, data: dict[str, Any]) -> Menu:
        app = await self.get(app_uuid)
        self.mutable(app)
        type_ = data.get("type")
        if type_ not in ("dir", "menu"):
            raise Invalid("VALIDATION_FAILED", t("menu.typeInvalid"), field="type")
        code = (data.get("code") or "").strip()
        if not MENU_CODE_RE.match(code):
            raise Invalid(
                "VALIDATION_FAILED",
                t("menu.codeFormat"),
                field="code",
            )
        if await self.session.scalar(
            select(Menu.uuid).where(Menu.app_uuid == app.uuid, Menu.code == code)
        ):
            raise Conflict("MENU_CODE_EXISTS", t("menu.codeExists"))
        fields = self._check_menu_fields(
            type_,
            {
                "name": data.get("name"),
                "icon": data.get("icon"),
                "path": data.get("path"),
                "is_public": data.get("is_public"),
                "translations": data.get("translations"),
            }
            if type_ == "menu"
            else {k: data.get(k) for k in ("name", "icon", "translations")},
        )
        parent_uuid = data.get("parent_uuid")
        await self._check_menu_parent(app.uuid, parent_uuid)
        await self._check_menu_path(app.uuid, fields.get("path"))
        sort = await self.session.scalar(
            select(func.coalesce(func.max(Menu.sort), 0) + 1).where(
                Menu.app_uuid == app.uuid, Menu.parent_uuid == parent_uuid
            )
        )
        menu = Menu(
            app_uuid=app.uuid, parent_uuid=parent_uuid, type=type_, code=code, sort=sort, **fields
        )
        self.session.add(menu)
        await self.session.flush()
        record(
            self.session,
            self.actor,
            "menu.create",
            "menu",
            menu.uuid,
            f"{app.name} · {menu.name}",
            code=code,
            path=menu.path,
        )
        return menu

    async def update_menu(self, uuid: UUID, data: dict[str, Any]) -> Menu:
        menu = await self._menu(uuid)
        self.mutable(await self.get(menu.app_uuid))
        fields = self._check_menu_fields(menu.type, data)
        if "path" in fields:
            await self._check_menu_path(menu.app_uuid, fields["path"], exclude=menu.uuid)
        if "parent_uuid" in data and data["parent_uuid"] != menu.parent_uuid:
            await self._check_menu_parent(menu.app_uuid, data["parent_uuid"], self_uuid=menu.uuid)
            menu.parent_uuid = data["parent_uuid"]
        for k, v in fields.items():
            setattr(menu, k, v)
        record(self.session, self.actor, "menu.update", "menu", menu.uuid, menu.name)
        await self.session.flush()
        return menu

    async def move_menu_up(self, uuid: UUID) -> None:
        menu = await self._menu(uuid)
        self.mutable(await self.get(menu.app_uuid))
        siblings = list(
            await self.session.scalars(
                select(Menu)
                .where(Menu.app_uuid == menu.app_uuid, Menu.parent_uuid == menu.parent_uuid)
                .order_by(Menu.sort, Menu.id)
            )
        )
        i = siblings.index(menu)
        if i > 0:
            for n, m in enumerate(siblings):
                m.sort = n
            siblings[i - 1].sort, menu.sort = menu.sort, siblings[i - 1].sort
        await self.session.flush()

    async def delete_menu(self, uuid: UUID, dry_run: bool = False) -> RolesAffectedOut:
        menu = await self._menu(uuid)
        app = await self.get(menu.app_uuid)
        self.mutable(app)
        if await self.session.scalar(
            select(Menu.uuid).where(Menu.parent_uuid == menu.uuid).limit(1)
        ):
            raise Conflict("MENU_HAS_CHILDREN", t("menu.hasChildren"))
        roles = list(
            await self.session.scalars(
                select(Role)
                .join(RoleMenu, RoleMenu.role_uuid == Role.uuid)
                .where(RoleMenu.menu_uuid == menu.uuid)
            )
        )
        if not dry_run:
            await self.session.delete(menu)
            await self.session.flush()
            record(
                self.session,
                self.actor,
                "menu.delete",
                "menu",
                menu.uuid,
                f"{app.name} · {menu.name}",
                roles=[r.name for r in roles],
            )
        return {"roles": [r.said("name") for r in roles]}

    async def data_types(self, app_uuid: UUID | None = None) -> builtins.list[DataType]:
        stmt = select(DataType).order_by(DataType.id)
        if app_uuid:
            stmt = stmt.where(DataType.app_uuid == app_uuid)
        return list(await self.session.scalars(stmt))

    async def data_types_of(self, app_uuids: Iterable[UUID]) -> builtins.list[tuple[DataType, str]]:
        rows = await self.session.execute(
            select(DataType, App)
            .join(App, App.uuid == DataType.app_uuid)
            .where(DataType.app_uuid.in_(list(app_uuids)))
            .order_by(DataType.id)
        )
        return [(d, app.said("name")) for d, app in rows.tuples()]

    async def create_data_type(
        self,
        app_uuid: UUID,
        code: str,
        name: str,
        description: str | None,
        translations: codes.Names | None = None,
        readers: Sequence[str] = (),
    ) -> DataType:
        app = await self.get(app_uuid)
        self.mutable(app)
        code = data_code(code)
        if await self.session.scalar(select(DataType.uuid).where(DataType.code == code)):
            raise Conflict("DATA_TYPE_EXISTS", t("dataType.exists"))
        dt = DataType(
            app_uuid=app.uuid,
            code=code,
            name=require_text(name, "name", t("catalog.name"), 32),
            description=describe(description),
            translations=codes.translations(translations, "name", "description"),
        )
        self.session.add(dt)
        await self.session.flush()
        await TypeAccess(self.session).set_readers({dt.uuid: readers})
        record(
            self.session,
            self.actor,
            "data_type.create",
            "data_type",
            dt.uuid,
            f"{app.name} · {code}",
        )
        return dt

    async def _data_type(self, uuid: UUID) -> DataType:
        dt = (
            await self.session.execute(select(DataType).where(DataType.uuid == uuid))
        ).scalar_one_or_none()
        if dt is None:
            raise NotFound("DATA_TYPE_NOT_FOUND", t("dataType.notFound"))
        return dt

    async def update_data_type(self, uuid: UUID, data: dict[str, Any]) -> DataType:
        dt = await self._data_type(uuid)
        if "name" in data:
            dt.name = require_text(data["name"], "name", t("catalog.name"), 32)
        if "description" in data:
            dt.description = describe(data["description"])
        if "translations" in data:
            dt.translations = codes.translations(data["translations"], "name", "description")
        if data.get("readers") is not None:
            await TypeAccess(self.session).set_readers({dt.uuid: data["readers"]})
        await self.session.flush()
        return dt

    async def delete_data_type(self, uuid: UUID, in_use: int) -> None:
        dt = await self._data_type(uuid)
        self.keep(await self.get(dt.app_uuid), t("app.actionDeleteDataType"))
        if in_use:
            raise Conflict(
                "DATA_TYPE_IN_USE",
                t(
                    "dataType.inUse",
                    in_use=in_use,
                ),
                count=in_use,
            )
        await self.session.delete(dt)
        record(self.session, self.actor, "data_type.delete", "data_type", dt.uuid, dt.code)
        await self.session.flush()
