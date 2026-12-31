from __future__ import annotations

from typing import Any
from uuid import UUID

from atlas_base import uuid7
from sqlalchemy import delete, select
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
    Translated,
)
from ..errors import Conflict
from ..i18n import t
from ..kernel.audit import Actor, record
from ..kernel.tenancy import platform_scope
from ..states import CatalogSource, MenuType
from .apps import AppCatalog
from .builtin import BUILTIN
from .codes import (
    Names,
    data_code,
    describe,
    op_code,
    op_text,
    role_code,
    spelled,
    translations,
)
from .roles import RoleService
from .spec import CatalogSpec, DataTypeSpec, OperationSpec, RoleSpec
from .type_access import TypeAccess

__all__ = ["CatalogSync", "sync_builtin"]


def _names(
    spec: OperationSpec | DataTypeSpec | RoleSpec, row: Translated | None, *fields: str
) -> Names | None:
    said = translations(spec.translations or spelled(spec, *fields), *fields)
    return said or (row.translations if row else None)


async def sync_builtin(session: AsyncSession) -> None:
    with platform_scope(session):
        await CatalogSync(session, Actor.system()).apply(BUILTIN)


class CatalogSync:
    def __init__(self, session: AsyncSession, actor: Actor) -> None:
        self.session = session
        self.actor = actor
        self.apps = AppCatalog(session, actor)
        self.roles = RoleService(session, actor)

    async def apply(self, spec: CatalogSpec) -> App:
        app = await self._app(spec)
        ops = await self._operations(app, spec)
        menus = await self._menus(app, spec) if spec.builtin else {}
        await self._data_types(app, spec)
        await self._roles(app, spec, ops, menus)
        await self.session.flush()
        return app

    def _record(self, spec: CatalogSpec, *what: Any, **detail: Any) -> None:
        if not spec.builtin:
            record(self.session, self.actor, *what, **detail)

    async def _app(self, spec: CatalogSpec) -> App:
        which = App.is_builtin.is_(True) if spec.builtin else App.code == spec.code
        app = await self.session.scalar(select(App).where(which))
        if spec.builtin:
            if app is None:
                app = App(
                    name=spec.name, icon=spec.icon, description=spec.description, is_builtin=True
                )
                self.session.add(app)
            app.translations = translations(
                spelled(spec, "name", "description"), "name", "description"
            )
            await self.session.flush()
            return app
        if app is None:
            app, _secret = await self.apps.create(
                spec.name,
                spec.description,
                spec.icon,
                spec.code,
                spec.home_url,
                spec.system_only,
                spec.translations,
            )
            return app
        wanted = {
            k: getattr(spec, k)
            for k in ("name", "description", "icon", "home_url", "system_only", "translations")
        }
        return await self.apps.update(app.uuid, {k: v for k, v in wanted.items() if v is not None})

    async def _operations(self, app: App, spec: CatalogSpec) -> dict[str, Operation]:
        ops = {o.code: o for o in await self.apps.operations(app.uuid)}
        source = CatalogSource.BUILTIN if spec.builtin else CatalogSource.MANUAL
        last = max((o.sort for o in ops.values()), default=0)
        for i, o in enumerate(spec.operations):
            module, name = op_text(o.module, o.name)
            row = ops.get(o.code)
            said = _names(o, row, "module", "name")
            if row is None:
                last += 1
                row = ops[o.code] = Operation(
                    uuid=uuid7(),
                    app_uuid=app.uuid,
                    module=module,
                    code=op_code(o.code),
                    name=name,
                    sort=i if spec.builtin else last,
                    source=source,
                    translations=said,
                )
                self.session.add(row)
                self._record(
                    spec, "operation.create", "operation", row.uuid, f"{app.name} · {row.code}"
                )
                continue
            if (row.module, row.name, row.translations) != (module, name, said):
                row.module, row.name, row.translations = module, name, said
                self._record(spec, "operation.update", "operation", row.uuid, row.code)
            if spec.builtin:
                row.sort, row.source = i, source
        if spec.builtin:
            gone = ops.keys() - {o.code for o in spec.operations}
            if gone:
                await self.session.execute(
                    delete(Operation).where(Operation.uuid.in_([ops.pop(c).uuid for c in gone]))
                )
        await self.session.flush()
        return ops

    async def _menus(self, app: App, spec: CatalogSpec) -> dict[str, Menu]:
        menus = {m.code: m for m in await self.apps.menus(app.uuid)}
        for i, m in enumerate(spec.menus):
            row = menus.get(m.code)
            if row is None:
                row = menus[m.code] = Menu(
                    uuid=uuid7(), app_uuid=app.uuid, type=MenuType.MENU, code=m.code
                )
                self.session.add(row)
            row.name, row.icon, row.path, row.is_public = m.name, m.icon, m.path, m.is_public
            row.sort, row.source = i, CatalogSource.BUILTIN
            row.translations = translations(spelled(m, "name"), "name")
        gone = menus.keys() - {m.code for m in spec.menus}
        if gone:
            await self.session.execute(
                delete(Menu).where(Menu.uuid.in_([menus.pop(c).uuid for c in gone]))
            )
        await self.session.flush()
        return menus

    async def _data_types(self, app: App, spec: CatalogSpec) -> None:
        if not spec.data_types:
            return
        rows = {
            d.code: d
            for d in await self.session.scalars(
                select(DataType).where(DataType.code.in_([d.code for d in spec.data_types]))
            )
        }
        for d in spec.data_types:
            name = require_text(d.name, "name", t("catalog.name"), 32)
            row = rows.get(d.code)
            said = _names(d, row, "name", "description")
            if row is None:
                row = DataType(
                    uuid=uuid7(),
                    app_uuid=app.uuid,
                    code=data_code(d.code),
                    name=name,
                    description=describe(d.description),
                    translations=said,
                )
                self.session.add(row)
                rows[d.code] = row
                self._record(
                    spec, "data_type.create", "data_type", row.uuid, f"{app.name} · {d.code}"
                )
            elif row.app_uuid != app.uuid:
                raise Conflict("DATA_TYPE_EXISTS", t("dataType.ownedByOther", d_code=d.code))
            else:
                row.name, row.description, row.translations = name, describe(d.description), said
        await self.session.flush()
        await TypeAccess(self.session).set_readers(
            {rows[d.code].uuid: d.readers for d in spec.data_types if d.readers is not None}
        )

    async def _existing_roles(self, app: App, spec: CatalogSpec) -> dict[str, Role]:
        stmt = select(Role).where(Role.code.in_([role_code(r.code) for r in spec.roles]))
        if spec.builtin:
            stmt = stmt.where(Role.tenant_uuid.is_(None))
        with platform_scope(self.session):
            rows = {r.code: r for r in await self.session.scalars(stmt)}
        if taken := [r.code for r in rows.values() if r.app_uuid != app.uuid or not r.shared]:
            raise Conflict("ROLE_CODE_EXISTS", t("role.codesExist", taken=sorted(taken)))
        return rows

    async def _roles(
        self, app: App, spec: CatalogSpec, ops: dict[str, Operation], menus: dict[str, Menu]
    ) -> None:
        if not spec.roles:
            return
        rows = await self._existing_roles(app, spec)
        for r in spec.roles:
            name = require_text(r.name, "name", t("role.name"), 32)
            description = describe(r.description)
            row = rows.get(r.code)
            said = _names(r, row, "name", "description")
            if row is None:
                row = rows[r.code] = Role(
                    uuid=uuid7(),
                    app_uuid=app.uuid,
                    code=r.code,
                    name=name,
                    description=description,
                    translations=said,
                    system_only=r.system_only,
                    is_builtin=spec.builtin,
                    created_by=self.actor.user_uuid,
                    updated_by=self.actor.user_uuid,
                )
                self.session.add(row)
                action = "role.create"
            elif (row.name, row.description, row.translations, row.system_only) != (
                name,
                description,
                said,
                r.system_only,
            ):
                if not spec.builtin:
                    self.roles.mutable(row)
                row.name, row.description, row.translations = name, description, said
                row.system_only = r.system_only
                row.version += 1
                action = "role.update"
            else:
                continue
            self._record(spec, action, "role", row.uuid, f"{app.name} · {name}")
        await self.session.flush()
        by_uuid = {r.uuid: r for r in rows.values()}
        wanted = {rows[r.code].uuid: {ops[c].uuid for c in r.operations} for r in spec.roles}
        bound = await self.roles.operations_of(wanted)
        changed = [rid for rid, want in wanted.items() if set(bound[rid]) != want]
        if changed:
            await self.session.execute(
                delete(RoleOperation).where(RoleOperation.role_uuid.in_(changed))
            )
        for rid in changed:
            self.session.add_all(
                RoleOperation(role_uuid=rid, operation_uuid=o) for o in wanted[rid]
            )
            by_uuid[rid].version += 1
            self._record(
                spec,
                "role.operations",
                "role",
                rid,
                by_uuid[rid].name,
                operations=sorted(c for c, o in ops.items() if o.uuid in wanted[rid]),
            )
        if spec.builtin:
            await self._role_menus(
                {rows[r.code].uuid: [menus[c].uuid for c in r.menus] for r in spec.roles}
            )

    async def _role_menus(self, wanted: dict[UUID, list[UUID]]) -> None:
        await self.session.execute(delete(RoleMenu).where(RoleMenu.role_uuid.in_(list(wanted))))
        self.session.add_all(
            RoleMenu(role_uuid=rid, menu_uuid=m) for rid, ids in wanted.items() for m in ids
        )
