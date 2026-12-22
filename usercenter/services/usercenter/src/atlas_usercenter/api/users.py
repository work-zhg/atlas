"""用户管理接口。"""

from __future__ import annotations

from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter, Query
from pydantic import BaseModel
from sqlalchemy import select

from ..common import Page, iso
from ..db.models import App, Dept, User
from ..org.service import OrgService
from ..perm.data import DataService
from ..perm.effective import accessible_apps, authz_snapshots, effective_roles, path_uuids
from ..perm.service import GrantService
from ..perm.views import positions_of, roles_and_positions
from ..user.service import UserService
from .deps import Principal, SessionDep, SettingsDep, require
from .views import app_view, login_log_view, user_brief, user_view

router = APIRouter(prefix="/api/v1/users", tags=["users"])


class UserCreate(BaseModel):
    name: str
    account: str
    email: str
    phone: str | None = None
    dept_id: UUID


class UserUpdate(BaseModel):
    name: str | None = None
    email: str | None = None
    phone: str | None = None
    dept_id: UUID | None = None
    version: int | None = None


class DisableBody(BaseModel):
    reason: str | None = None


async def _dept_paths(session: SessionDep) -> dict[UUID, list[str]]:
    depts = {d.uuid: d for d in await session.scalars(select(Dept))}
    return {u: [depts[x].name for x in path_uuids(d.path) if x in depts] for u, d in depts.items()}


async def _digital_extra(session: SessionDep, user: User) -> dict[str, Any]:
    return (await _digital_extras(session, [user])).get(user.uuid, {})


async def _digital_extras(session: SessionDep, users: list[User]) -> dict[UUID, dict[str, Any]]:
    """数字员工的负责人、来源应用（数字员工设计 §3.4），一页一起查。人没有这些。"""
    digital = [u for u in users if u.is_digital]
    if not digital:
        return {}
    owner_ids = {u.owner_uuid for u in digital if u.owner_uuid is not None}
    app_ids = {u.source_app_uuid for u in digital if u.source_app_uuid is not None}
    owners = (
        {o.uuid: o for o in await session.scalars(select(User).where(User.uuid.in_(owner_ids)))}
        if owner_ids
        else {}
    )
    apps = (
        {a.uuid: a for a in await session.scalars(select(App).where(App.uuid.in_(app_ids)))}
        if app_ids
        else {}
    )
    out: dict[UUID, dict[str, Any]] = {}
    for u in digital:
        app = apps.get(u.source_app_uuid) if u.source_app_uuid else None
        out[u.uuid] = {
            "owner": user_brief(owners.get(u.owner_uuid) if u.owner_uuid else None),
            "source_app": {"id": str(app.uuid), "name": app.name, "code": app.code}
            if app
            else None,
        }
    return out


@router.get("")
async def list_users(
    session: SessionDep,
    settings: SettingsDep,
    status: str | None = None,
    dept_id: UUID | None = None,
    q: str | None = None,
    type: Literal["human", "digital"] = "human",
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=200),
    p: Principal = require("user:view"),
) -> dict[str, Any]:
    """type=digital：数字员工单独列（不进组织树，与组织架构并列的入口）。"""
    res = await UserService(session, p.actor, settings).list(
        status=status, dept_uuid=dept_id, q=q, page=Page(page, size), user_type=type
    )
    paths = await _dept_paths(session)
    users = [user for user, _cred, _st in res["rows"]]
    # ★ 整页一起查角色、岗位、数字员工的负责人与来源应用：原先逐人查（N+1）
    extras = await roles_and_positions(session, users)
    digital = await _digital_extras(session, users)
    items = []
    for user, cred, _st in res["rows"]:
        uc_roles, positions = extras[user.uuid]
        items.append(
            user_view(
                user,
                cred,
                dept_path=paths.get(user.dept_uuid, []) if user.dept_uuid else [],
                positions=positions,
                uc_roles=uc_roles,
                **digital.get(user.uuid, {}),
            )
        )
    return {"total": res["total"], "counts": res["counts"], "items": items}


@router.post("", status_code=201)
async def create_user(
    body: UserCreate,
    session: SessionDep,
    settings: SettingsDep,
    p: Principal = require("user:create"),
) -> dict[str, Any]:
    data = body.model_dump()
    data["dept_uuid"] = data.pop("dept_id")
    user, temp = await UserService(session, p.actor, settings).create(data)
    svc = UserService(session, p.actor, settings)
    return {"user": user_view(user, await svc.credential(user.uuid)), "temp_password": temp}


@router.get("/{user_id}")
async def get_user(
    user_id: UUID, session: SessionDep, settings: SettingsDep, p: Principal = require("user:view")
) -> dict[str, Any]:
    svc = UserService(session, p.actor, settings)
    user = await svc.get(user_id)
    org = OrgService(session, p.actor)
    manager, source = await org.manager_of(user)
    paths = await _dept_paths(session)
    eff = await effective_roles(session, user)
    return user_view(
        user,
        await svc.credential(user.uuid),
        dept_path=paths.get(user.dept_uuid, []) if user.dept_uuid else [],
        positions=await positions_of(session, user),
        uc_roles=[e.role.name for e in eff.values() if e.role.is_builtin],
        manager={**user_brief(manager), "source": source} if manager else None,  # type: ignore[dict-item]
        **await _digital_extra(session, user),
    )


@router.patch("/{user_id}")
async def update_user(
    user_id: UUID,
    body: UserUpdate,
    session: SessionDep,
    settings: SettingsDep,
    p: Principal = require("user:edit"),
) -> dict[str, Any]:
    data = body.model_dump(exclude_unset=True)
    version = data.pop("version", None)
    if "dept_id" in data:
        data["dept_uuid"] = data.pop("dept_id")
    svc = UserService(session, p.actor, settings)
    user, cleared = await svc.update(user_id, data, version=version)
    return {"user": user_view(user, await svc.credential(user.uuid)), "leaders_cleared": cleared}


@router.post("/{user_id}/disable")
async def disable(
    user_id: UUID,
    body: DisableBody,
    session: SessionDep,
    settings: SettingsDep,
    p: Principal = require("user:disable"),
) -> dict[str, Any]:
    svc = UserService(session, p.actor, settings)
    user = await svc.disable(user_id, body.reason)
    return user_view(user, await svc.credential(user.uuid))


@router.post("/{user_id}/enable")
async def enable(
    user_id: UUID,
    session: SessionDep,
    settings: SettingsDep,
    p: Principal = require("user:disable"),
) -> dict[str, Any]:
    svc = UserService(session, p.actor, settings)
    user = await svc.enable(user_id)
    return user_view(user, await svc.credential(user.uuid))


@router.post("/{user_id}/unlock")
async def unlock(
    user_id: UUID,
    session: SessionDep,
    settings: SettingsDep,
    p: Principal = require("user:disable"),
) -> dict[str, Any]:
    svc = UserService(session, p.actor, settings)
    user = await svc.unlock(user_id)
    return user_view(user, await svc.credential(user.uuid))


@router.post("/{user_id}/reset-password")
async def reset_password(
    user_id: UUID,
    session: SessionDep,
    settings: SettingsDep,
    p: Principal = require("user:reset_pwd"),
) -> dict[str, Any]:
    user, temp, expires = await UserService(session, p.actor, settings).reset_password(user_id)
    return {"user_id": str(user.uuid), "temp_password": temp, "temp_expires_at": iso(expires)}


@router.get("/{user_id}/login-logs")
async def login_logs(
    user_id: UUID,
    session: SessionDep,
    settings: SettingsDep,
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=100),
    p: Principal = require("user:view"),
) -> dict[str, Any]:
    logs, total = await UserService(session, p.actor, settings).login_logs(
        user_id, Page(page, size)
    )
    return {"items": [login_log_view(log) for log in logs], "total": total}


@router.get("/{user_id}/apps")
async def user_apps(
    user_id: UUID, session: SessionDep, settings: SettingsDep, p: Principal = require("user:view")
) -> list[dict[str, Any]]:
    user = await UserService(session, p.actor, settings).get(user_id)
    apps = list(
        await session.scalars(select(App).where(App.is_builtin.is_(False)).order_by(App.id))
    )
    # 停用了的应用也列出来（界面标「已停用」），前提是他有权用
    usable = await accessible_apps(session, user, apps, include_disabled_apps=True)
    return [app_view(a) for a in apps if a.uuid in usable]


@router.get("/{user_id}/data")
async def user_data(
    user_id: UUID,
    session: SessionDep,
    settings: SettingsDep,
    page: int = Query(1, ge=1),
    size: int = Query(50, ge=1, le=200),
    p: Principal = require("grant:view"),
) -> dict[str, Any]:
    """他能访问的数据（分页）；types 是整类授权（「全部 xx」）。用户详情「权限」分页用。"""
    user = await UserService(session, p.actor, settings).get(user_id)
    return await DataService(session, p.actor).of_user(user, Page(page, size))


@router.get("/{user_id}/effective")
async def effective(
    user_id: UUID, session: SessionDep, settings: SettingsDep, p: Principal = require("grant:view")
) -> dict[str, Any]:
    """有效权限：角色及来源、各应用的操作码与菜单（用户详情「权限」分页）。数据权限见 /data。"""
    user = await UserService(session, p.actor, settings).get(user_id)
    eff = await effective_roles(session, user)
    apps = {
        a.uuid: a
        for a in await session.scalars(select(App).order_by(App.is_builtin.desc(), App.id))
    }
    roles = [
        {
            "id": str(e.role.uuid),
            "name": e.role.name,
            "code": e.role.code,
            "app": apps[e.role.app_uuid].name,
            "sources": [s.label for s in e.sources],
        }
        for e in eff.values()
    ]
    snaps = await authz_snapshots(session, user, list(apps.values()), roles=eff)
    per_app = [
        {"app": app_view(a), **snaps[a.uuid]}
        for a in apps.values()
        if a.is_builtin or snaps[a.uuid]["can_access"]
    ]
    grants = await GrantService(session, p.actor).subject_grants("user", user.uuid)
    return {"roles": roles, "apps": per_app, "grants": grants}
