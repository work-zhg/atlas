from __future__ import annotations

from typing import TypedDict
from uuid import UUID

from fastapi import APIRouter
from pydantic import BaseModel

from ..authz.effective import EffectivePermissions, RoleUsageOut
from ..catalog.apps import AppCatalog, AppCounts
from ..catalog.codes import Names
from ..catalog.enablement import AppEnablement
from ..catalog.menus import MenuNode, visible_menus
from ..catalog.roles import RoleService
from ..catalog.type_access import TypeAccess
from ..dataperm.objects import DataObjects
from ..db.models import App
from ..directory.lookup import get_person
from ..errors import Forbidden, NotFound
from ..i18n import t
from ..states import Status
from .deps import Principal, PrincipalDep, SessionDep, require
from .views import (
    AppOut,
    DataTypeOut,
    DataTypeRow,
    MenuRow,
    OperationRow,
    RoleDetailOut,
    RoleOut,
    app_view,
    data_type_view,
    menu_view,
    op_view,
    role_view,
)

router = APIRouter(prefix="/api/v1", tags=["apps"])


def _can_view_meta(p: Principal) -> None:
    if not p.has("role:view"):
        raise Forbidden("PERMISSION_DENIED", t("operation.missingRoleView"))


class RoleCreate(BaseModel):
    name: str
    code: str
    description: str | None = None
    copy_from: UUID | None = None
    translations: Names | None = None


class RoleUpdate(BaseModel):
    name: str | None = None
    description: str | None = None
    translations: Names | None = None


class IdsBody(BaseModel):
    ids: list[UUID]


class TenantAppOut(AppOut, AppCounts):
    """企业里看到的应用。"""

    enabled: bool


async def _usable_apps(svc: AppCatalog, session: SessionDep, p: Principal) -> list[App]:
    apps = [a for a in await svc.list() if a.status == Status.ACTIVE]
    usable = await AppEnablement.on(session).usable(p.tenant, apps)
    return [a for a in apps if a.uuid in usable]


@router.get("/apps")
async def list_apps(session: SessionDep, p: PrincipalDep) -> list[TenantAppOut]:
    """本租户能用的应用：平台在用的、没有对本租户停用的都在。"""
    _can_view_meta(p)
    svc = AppCatalog(session, p.actor)
    apps = await _usable_apps(svc, session, p)
    counts = await svc.counts(a.uuid for a in apps)
    return [_tenant_view(a, counts[a.uuid]) for a in apps]


@router.get("/apps/{app_id}")
async def get_app(app_id: UUID, session: SessionDep, p: PrincipalDep) -> TenantAppOut:
    _can_view_meta(p)
    svc = AppCatalog(session, p.actor)
    app = next((a for a in await _usable_apps(svc, session, p) if a.uuid == app_id), None)
    if app is None:
        raise NotFound("APP_NOT_FOUND", t("app.notFound"))
    return _tenant_view(app, await svc.counts_of(app.uuid))


def _public(app: App) -> AppOut:
    return {**app_view(app), "app_key": None, "secret_tail": None}


def _tenant_view(app: App, counts: AppCounts) -> TenantAppOut:
    return {**_public(app), **counts, "enabled": True}


@router.get("/apps/{app_id}/operations")
async def list_ops(app_id: UUID, session: SessionDep, p: PrincipalDep) -> list[OperationRow]:
    _can_view_meta(p)
    svc = AppCatalog(session, p.actor)
    ops = await RoleService(session, p.actor).offered(await svc.operations(app_id))
    roles = await svc.op_roles(o.uuid for o in ops)
    return [{**op_view(o), "roles": roles.get(o.uuid, [])} for o in ops]


@router.get("/apps/{app_id}/menus")
async def list_menus(app_id: UUID, session: SessionDep, p: PrincipalDep) -> list[MenuRow]:
    _can_view_meta(p)
    svc = AppCatalog(session, p.actor)
    counts = await svc.menu_role_counts(app_id)
    return [{**menu_view(m), "role_count": counts.get(m.uuid, 0)} for m in await svc.menus(app_id)]


class MenuPreviewOut(TypedDict):
    can_access: bool
    roles: list[str]
    menus: list[MenuNode]
    visible_ids: list[str]


@router.get("/apps/{app_id}/menus/preview")
async def preview_menus(
    app_id: UUID, user_id: UUID, session: SessionDep, p: PrincipalDep
) -> MenuPreviewOut:
    """按用户预览可见菜单（与开放接口返回的 menus 一致）。"""
    _can_view_meta(p)
    app = await AppCatalog(session, p.actor).get(app_id)
    user = await get_person(session, user_id)
    access = await AppEnablement.on(session).can_use(user, app)
    eff = await EffectivePermissions(session).roles(user) if access else {}
    mine = {k: v for k, v in eff.items() if v.role.app_uuid == app.uuid}
    tree, visible = (
        (await visible_menus(session, [app.uuid], list(mine)))[app.uuid] if access else ([], set())
    )
    return {
        "can_access": access,
        "roles": [v.role.said("name") for v in mine.values()],
        "menus": tree,
        "visible_ids": [str(v) for v in visible],
    }


class RoleRowOut(RoleOut):
    operation_count: int
    holder_count: int


async def _role_views(
    svc: RoleService, session: SessionDep, app_ids: list[UUID]
) -> dict[UUID, list[RoleRowOut]]:
    roles = await svc.of_apps(app_ids)
    ids = [r.uuid for r in roles]
    ops = await svc.operations_of(ids)
    holders = await EffectivePermissions(session).holder_counts(ids)
    out: dict[UUID, list[RoleRowOut]] = {a: [] for a in app_ids}
    for r in roles:
        out[r.app_uuid].append(
            {
                **role_view(r),
                "operation_count": len(ops[r.uuid]),
                "holder_count": holders[r.uuid],
            }
        )
    return out


@router.get("/apps/{app_id}/roles")
async def list_roles(app_id: UUID, session: SessionDep, p: PrincipalDep) -> list[RoleRowOut]:
    _can_view_meta(p)
    return (await _role_views(RoleService(session, p.actor), session, [app_id]))[app_id]


class AppRolesOut(TypedDict):
    app: AppOut
    roles: list[RoleRowOut]


@router.get("/roles")
async def all_roles(session: SessionDep, p: PrincipalDep) -> list[AppRolesOut]:
    """本租户看得到的全部角色，按应用分组（角色页、授权弹窗一次取齐，不逐个应用问）。

    不分页：角色是人工配的，一个应用几个到十几个；应用数量也有限。
    """
    _can_view_meta(p)
    svc = AppCatalog(session, p.actor)
    apps = await _usable_apps(svc, session, p)
    views = await _role_views(RoleService(session, p.actor), session, [a.uuid for a in apps])
    return [{"app": _public(a), "roles": views[a.uuid]} for a in apps if views[a.uuid]]


@router.post("/apps/{app_id}/roles", status_code=201)
async def create_role(
    app_id: UUID, body: RoleCreate, session: SessionDep, p: Principal = require("role:manage")
) -> RoleOut:
    r = await RoleService(session, p.actor).create(
        app_id, body.name, body.code, body.description, body.copy_from
    )
    return role_view(r)


@router.get("/roles/{role_id}")
async def get_role(role_id: UUID, session: SessionDep, p: PrincipalDep) -> RoleDetailOut:
    _can_view_meta(p)
    svc = RoleService(session, p.actor)
    r = await svc.get(role_id)
    return {
        **role_view(r),
        "operation_ids": [str(x) for x in await svc.operations(r.uuid)],
        "menu_ids": [str(x) for x in await svc.menus(r.uuid)],
    }


@router.patch("/roles/{role_id}")
async def update_role(
    role_id: UUID, body: RoleUpdate, session: SessionDep, p: Principal = require("role:manage")
) -> RoleOut:
    return role_view(
        await RoleService(session, p.actor).update(role_id, body.model_dump(exclude_unset=True))
    )


@router.put("/roles/{role_id}/operations")
async def set_role_ops(
    role_id: UUID, body: IdsBody, session: SessionDep, p: Principal = require("role:manage")
) -> RoleOut:
    return role_view(await RoleService(session, p.actor).set_operations(role_id, body.ids))


@router.put("/roles/{role_id}/menus")
async def set_role_menus(
    role_id: UUID, body: IdsBody, session: SessionDep, p: Principal = require("role:manage")
) -> RoleOut:
    return role_view(await RoleService(session, p.actor).set_menus(role_id, body.ids))


@router.delete("/roles/{role_id}")
async def delete_role(
    role_id: UUID, session: SessionDep, dry_run: bool = False, p: Principal = require("role:manage")
) -> RoleUsageOut:
    svc = RoleService(session, p.actor)
    role = svc.mutable(await svc.get(role_id))
    impact = await EffectivePermissions(session).usage(role)
    if not dry_run:
        await svc.delete(role, impact)
    return impact


@router.get("/apps/{app_id}/data-types")
async def list_data_types(app_id: UUID, session: SessionDep, p: PrincipalDep) -> list[DataTypeRow]:
    _can_view_meta(p)
    svc = AppCatalog(session, p.actor)
    types = await svc.data_types(app_id)
    counts = await DataObjects(session).counts_by_type(d.uuid for d in types)
    readers = await TypeAccess(session).readers(d.uuid for d in types)
    return [
        {**data_type_view(d), "data_count": counts.get(d.uuid, 0), "readers": readers[d.uuid]}
        for d in types
    ]


class AppDataTypeOut(DataTypeOut):
    app: str


@router.get("/data-types")
async def all_data_types(session: SessionDep, p: PrincipalDep) -> list[AppDataTypeOut]:
    """数据权限页：本租户能用的应用的数据编码（编码、名称、所属应用）。所有登录用户可见。"""
    svc = AppCatalog(session, p.actor)
    apps = await _usable_apps(svc, session, p)
    found = await svc.data_types_of(a.uuid for a in apps)
    return [{**data_type_view(d), "app": name} for d, name in found]
