"""应用接入接口（租户视角）：已开通的应用、可访问范围，操作 / 菜单 / 数据编码（只读），角色。

★ 应用目录（接入应用、凭据、启停、操作、菜单、数据编码、应用内置角色）归运营中心，
  经运营接口维护（api/ops.py，租户隔离设计 §3.3）；这里只读，租户里谁都改不了。
  租户能改的只有本租户的可访问范围和本租户自定义的角色。
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

from fastapi import APIRouter
from pydantic import BaseModel
from sqlalchemy import select

from ..app.service import AppService
from ..db.models import App, User
from ..errors import Forbidden, NotFound
from ..perm.effective import can_access, effective_roles, roles_holders, visible_menu_tree
from ..states import Status
from .deps import Principal, PrincipalDep, SessionDep, SettingsDep, require
from .views import app_view, data_type_view, menu_view, op_view, role_view

router = APIRouter(prefix="/api/v1", tags=["apps"])


def _can_view_meta(p: Principal) -> None:
    """操作目录、菜单、角色：role:view 可看（维护角色需要看到它们）。"""
    if not p.has("role:view"):
        raise Forbidden("PERMISSION_DENIED", "缺少操作权限：role:view")


class RoleCreate(BaseModel):
    name: str
    code: str
    description: str | None = None
    copy_from: UUID | None = None


class RoleUpdate(BaseModel):
    name: str | None = None
    description: str | None = None


class IdsBody(BaseModel):
    ids: list[UUID]


# ───────────────────────────── 应用


@router.get("/apps")
async def list_apps(session: SessionDep, p: PrincipalDep) -> list[dict[str, Any]]:
    """本租户看得到的应用：内置的，和开通了的。"""
    _can_view_meta(p)
    svc = AppService(session, p.actor)
    opened = await svc.enabled_apps()
    apps = [a for a in await svc.list() if a.is_builtin or a.uuid in opened]
    counts = await svc.counts(a.uuid for a in apps)
    return [_tenant_view(a, counts[a.uuid]) for a in apps]


@router.get("/apps/{app_id}")
async def get_app(app_id: UUID, session: SessionDep, p: PrincipalDep) -> dict[str, Any]:
    _can_view_meta(p)
    svc = AppService(session, p.actor)
    app = await svc.get(app_id)
    if not app.is_builtin and app.uuid not in await svc.enabled_apps():
        raise NotFound("APP_NOT_FOUND", "应用不存在")
    return _tenant_view(app, await svc.counts_of(app.uuid))


def _tenant_view(app: App, counts: dict[str, int]) -> dict[str, Any]:
    # 应用凭据只给运营中心
    return {**app_view(app, **counts, enabled=True), "app_key": None, "secret_tail": None}


# ───────────────────────────── 操作


@router.get("/apps/{app_id}/operations")
async def list_ops(app_id: UUID, session: SessionDep, p: PrincipalDep) -> list[dict[str, Any]]:
    _can_view_meta(p)
    svc = AppService(session, p.actor)
    ops = await svc.operations(app_id)
    roles = await svc.op_roles(o.uuid for o in ops)
    return [op_view(o, roles=roles.get(o.uuid, [])) for o in ops]


# ───────────────────────────── 菜单


@router.get("/apps/{app_id}/menus")
async def list_menus(app_id: UUID, session: SessionDep, p: PrincipalDep) -> list[dict[str, Any]]:
    _can_view_meta(p)
    svc = AppService(session, p.actor)
    counts = await svc.menu_role_counts(app_id)
    return [menu_view(m, role_count=counts.get(m.uuid, 0)) for m in await svc.menus(app_id)]


@router.get("/apps/{app_id}/menus/preview")
async def preview_menus(
    app_id: UUID, user_id: UUID, session: SessionDep, p: PrincipalDep
) -> dict[str, Any]:
    """按用户预览可见菜单（与开放接口返回的 menus 一致）。"""
    _can_view_meta(p)
    app = await AppService(session, p.actor).get(app_id)
    user = (await session.execute(select(User).where(User.uuid == user_id))).scalar_one()
    access = await can_access(session, user, app)
    eff = await effective_roles(session, user) if access else {}
    mine = {k: v for k, v in eff.items() if v.role.app_uuid == app.uuid}
    tree, visible = (
        await visible_menu_tree(session, app.uuid, list(mine)) if access else ([], set())
    )
    return {
        "can_access": access,
        "roles": [v.role.name for v in mine.values()],
        "menus": tree,
        "visible_ids": [str(v) for v in visible],
    }


# ───────────────────────────── 角色


async def _role_views(
    svc: AppService, session: SessionDep, app_ids: list[UUID]
) -> dict[UUID, list[dict[str, Any]]]:
    """这些应用的角色，带操作数和未停用的持有人数 → {应用: [角色]}。"""
    roles = await svc.roles(app_ids)
    ids = [r.uuid for r in roles]
    ops = await svc.roles_ops(ids)
    holders = await roles_holders(session, ids)
    everyone = {uid for users in holders.values() for uid in users}
    active = (
        set(
            await session.scalars(
                select(User.uuid).where(User.uuid.in_(everyone), User.status == Status.ACTIVE)
            )
        )
        if everyone
        else set()
    )
    out: dict[UUID, list[dict[str, Any]]] = {a: [] for a in app_ids}
    for r in roles:
        out[r.app_uuid].append(
            role_view(
                r,
                operation_count=len(ops[r.uuid]),
                holder_count=len(active & holders[r.uuid].keys()),
            )
        )
    return out


@router.get("/apps/{app_id}/roles")
async def list_roles(app_id: UUID, session: SessionDep, p: PrincipalDep) -> list[dict[str, Any]]:
    _can_view_meta(p)
    return (await _role_views(AppService(session, p.actor), session, [app_id]))[app_id]


@router.get("/roles")
async def all_roles(session: SessionDep, p: PrincipalDep) -> list[dict[str, Any]]:
    """本租户看得到的全部角色，按应用分组（角色页、授权弹窗一次取齐，不逐个应用问）。

    不分页：角色是人工配的，一个应用几个到十几个；应用数量也有限。
    """
    _can_view_meta(p)
    svc = AppService(session, p.actor)
    opened = await svc.enabled_apps()
    apps = [a for a in await svc.list() if a.is_builtin or a.uuid in opened]
    views = await _role_views(svc, session, [a.uuid for a in apps])
    return [
        {"app": {**app_view(a), "app_key": None, "secret_tail": None}, "roles": views[a.uuid]}
        for a in apps
        if views[a.uuid]
    ]


@router.post("/apps/{app_id}/roles", status_code=201)
async def create_role(
    app_id: UUID, body: RoleCreate, session: SessionDep, p: Principal = require("role:manage")
) -> dict[str, Any]:
    r = await AppService(session, p.actor).create_role(
        app_id, body.name, body.code, body.description, body.copy_from
    )
    return role_view(r)


@router.get("/roles/{role_id}")
async def get_role(role_id: UUID, session: SessionDep, p: PrincipalDep) -> dict[str, Any]:
    _can_view_meta(p)
    svc = AppService(session, p.actor)
    r = await svc.get_role(role_id)
    return role_view(
        r,
        operation_ids=[str(x) for x in await svc.role_ops(r.uuid)],
        menu_ids=[str(x) for x in await svc.role_menus(r.uuid)],
    )


@router.patch("/roles/{role_id}")
async def update_role(
    role_id: UUID, body: RoleUpdate, session: SessionDep, p: Principal = require("role:manage")
) -> dict[str, Any]:
    return role_view(
        await AppService(session, p.actor).update_role(role_id, body.model_dump(exclude_unset=True))
    )


@router.put("/roles/{role_id}/operations")
async def set_role_ops(
    role_id: UUID, body: IdsBody, session: SessionDep, p: Principal = require("role:manage")
) -> dict[str, Any]:
    return role_view(await AppService(session, p.actor).set_role_operations(role_id, body.ids))


@router.put("/roles/{role_id}/menus")
async def set_role_menus(
    role_id: UUID, body: IdsBody, session: SessionDep, p: Principal = require("role:manage")
) -> dict[str, Any]:
    return role_view(await AppService(session, p.actor).set_role_menus(role_id, body.ids))


@router.delete("/roles/{role_id}")
async def delete_role(
    role_id: UUID, session: SessionDep, dry_run: bool = False, p: Principal = require("role:manage")
) -> dict[str, Any]:
    return await AppService(session, p.actor).delete_role(role_id, dry_run)


# ───────────────────────────── 数据编码


@router.get("/apps/{app_id}/data-types")
async def list_data_types(
    app_id: UUID, session: SessionDep, p: PrincipalDep
) -> list[dict[str, Any]]:
    _can_view_meta(p)
    svc = AppService(session, p.actor)
    types = await svc.data_types(app_id)
    counts = await svc.data_type_counts(d.uuid for d in types)
    return [data_type_view(d, data_count=counts.get(d.uuid, 0)) for d in types]


@router.get("/data-types")
async def all_data_types(session: SessionDep, p: PrincipalDep) -> list[dict[str, Any]]:
    """数据权限页：本租户开通了的应用的数据编码（编码、名称、所属应用）。所有登录用户可见。"""
    svc = AppService(session, p.actor)
    return [data_type_view(d, app=name) for d, name in await svc.tenant_data_types()]


_ = SettingsDep
