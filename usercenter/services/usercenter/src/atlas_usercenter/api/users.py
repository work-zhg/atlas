"""用户管理接口。"""

from __future__ import annotations

from typing import Literal, NotRequired, TypedDict
from uuid import UUID

from atlas_base import iso
from fastapi import APIRouter, Query
from pydantic import BaseModel

from .. import assembly
from ..auth.logs import LoginLogs
from ..authz.effective import AuthzOut, EffectivePermissions
from ..authz.grants import GrantService, SubjectGrantsOut
from ..catalog.apps import AppCatalog
from ..catalog.enablement import AppEnablement
from ..common import Page
from ..dataperm.read import DataPermissions, UserDataOut
from ..db.models import User
from ..directory.lookup import get_person
from ..directory.people import People, UserBrief, user_brief
from ..directory.persons import PersonCounts
from ..kernel.audit import Actor
from .deps import Principal, SessionDep, SettingsDep, require
from .views import AppOut, LoginLogOut, ManagerOut, UserOut, app_view, login_log_view, user_view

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


class SourceAppOut(TypedDict):
    id: str
    name: str
    code: str | None


class DigitalExtra(TypedDict):
    """数字员工才有的两项。"""

    owner: UserBrief | None
    source_app: SourceAppOut | None


async def _digital_extras(session: SessionDep, users: list[User]) -> dict[UUID, DigitalExtra]:
    """数字员工的负责人、来源应用（数字员工设计 §3.4），一页一起查。人没有这些。"""
    digital = [u for u in users if u.is_digital]
    if not digital:
        return {}
    owner_ids = {u.owner_uuid for u in digital if u.owner_uuid is not None}
    app_ids = {u.source_app_uuid for u in digital if u.source_app_uuid is not None}
    owners = {o.uuid: o for o in await People(session).by_ids(owner_ids)}
    apps = await AppCatalog(session, Actor.system()).by_ids(app_ids)
    out: dict[UUID, DigitalExtra] = {}
    for u in digital:
        app = apps.get(u.source_app_uuid) if u.source_app_uuid else None
        out[u.uuid] = {
            "owner": user_brief(owners.get(u.owner_uuid) if u.owner_uuid else None),
            "source_app": {"id": str(app.uuid), "name": app.name, "code": app.code}
            if app
            else None,
        }
    return out


class PersonOut(UserOut):
    """人员列表的一行。"""

    #: 从根部门到所在部门；数字员工不进组织树，为空
    dept_path: list[str]
    positions: list[str]
    #: 用户中心里的角色
    uc_roles: list[str]
    owner: NotRequired[UserBrief | None]
    source_app: NotRequired[SourceAppOut | None]


class PersonDetailOut(PersonOut):
    manager: ManagerOut | None


class PersonPageOut(TypedDict):
    total: int
    counts: PersonCounts
    items: list[PersonOut]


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
) -> PersonPageOut:
    """type=digital：数字员工单独列（不进组织树，与组织架构并列的入口）。"""
    res = await assembly.persons(session, p.actor, settings).list(
        status=status, dept_uuid=dept_id, q=q, page=Page(page, size), user_type=type
    )
    paths = await People(session).dept_paths()
    users = [user for user, _ in res.rows]
    # ★ 整页一起查角色、岗位、数字员工的负责人与来源应用：原先逐人查（N+1）
    extras = await EffectivePermissions(session).titles(users)
    digital = await _digital_extras(session, users)
    items: list[PersonOut] = []
    for user, cred in res.rows:
        uc_roles, positions = extras[user.uuid]
        row: PersonOut = {
            **user_view(user, cred),
            "dept_path": paths.get(user.dept_uuid, []) if user.dept_uuid else [],
            "positions": positions,
            "uc_roles": uc_roles,
        }
        if user.uuid in digital:
            row.update(digital[user.uuid])
        items.append(row)
    return {"total": res.total, "counts": res.counts, "items": items}


class PersonCreatedOut(TypedDict):
    user: UserOut
    temp_password: str


@router.post("", status_code=201)
async def create_user(
    body: UserCreate,
    session: SessionDep,
    settings: SettingsDep,
    p: Principal = require("user:create"),
) -> PersonCreatedOut:
    data = body.model_dump()
    data["dept_uuid"] = data.pop("dept_id")
    svc = assembly.persons(session, p.actor, settings)
    user, temp = await svc.create(data)
    return {"user": user_view(user, await svc.credentials.of(user.uuid)), "temp_password": temp}


@router.get("/{user_id}")
async def get_user(
    user_id: UUID, session: SessionDep, settings: SettingsDep, p: Principal = require("user:view")
) -> PersonDetailOut:
    svc = assembly.persons(session, p.actor, settings)
    user = await svc.get(user_id)
    org = assembly.org(session, p.actor)
    manager, source = await org.manager_of(user)
    paths = await People(session).dept_paths()
    uc_roles, positions = (await EffectivePermissions(session).titles([user]))[user.uuid]
    out: PersonDetailOut = {
        **user_view(user, await svc.credentials.of(user.uuid)),
        "dept_path": paths.get(user.dept_uuid, []) if user.dept_uuid else [],
        "positions": positions,
        "uc_roles": uc_roles,
        "manager": {**user_brief(manager), "source": source} if manager else None,
    }
    out.update((await _digital_extras(session, [user])).get(user.uuid, {}))
    return out


class PersonUpdatedOut(TypedDict):
    user: UserOut
    leaders_cleared: list[str]


@router.patch("/{user_id}")
async def update_user(
    user_id: UUID,
    body: UserUpdate,
    session: SessionDep,
    settings: SettingsDep,
    p: Principal = require("user:edit"),
) -> PersonUpdatedOut:
    data = body.model_dump(exclude_unset=True)
    version = data.pop("version", None)
    if "dept_id" in data:
        data["dept_uuid"] = data.pop("dept_id")
    svc = assembly.persons(session, p.actor, settings)
    user, cleared = await svc.update(user_id, data, version=version)
    return {
        "user": user_view(user, await svc.credentials.of(user.uuid)),
        "leaders_cleared": cleared,
    }


@router.post("/{user_id}/disable")
async def disable(
    user_id: UUID,
    body: DisableBody,
    session: SessionDep,
    settings: SettingsDep,
    p: Principal = require("user:disable"),
) -> UserOut:
    svc = assembly.persons(session, p.actor, settings)
    user = await svc.disable(user_id, body.reason)
    return user_view(user, await svc.credentials.of(user.uuid))


@router.post("/{user_id}/enable")
async def enable(
    user_id: UUID,
    session: SessionDep,
    settings: SettingsDep,
    p: Principal = require("user:disable"),
) -> UserOut:
    svc = assembly.persons(session, p.actor, settings)
    user = await svc.enable(user_id)
    return user_view(user, await svc.credentials.of(user.uuid))


@router.post("/{user_id}/unlock")
async def unlock(
    user_id: UUID,
    session: SessionDep,
    settings: SettingsDep,
    p: Principal = require("user:disable"),
) -> UserOut:
    svc = assembly.credentials(session, p.actor, settings)
    user = await svc.unlock(user_id)
    return user_view(user, await svc.of(user.uuid))


class PasswordResetOut(TypedDict):
    user_id: str
    temp_password: str
    temp_expires_at: str | None


@router.post("/{user_id}/reset-password")
async def reset_password(
    user_id: UUID,
    session: SessionDep,
    settings: SettingsDep,
    p: Principal = require("user:reset_pwd"),
) -> PasswordResetOut:
    user, temp, expires = await assembly.persons(session, p.actor, settings).reset_password(user_id)
    return {"user_id": str(user.uuid), "temp_password": temp, "temp_expires_at": iso(expires)}


class LoginLogPageOut(TypedDict):
    items: list[LoginLogOut]
    total: int


@router.get("/{user_id}/login-logs")
async def login_logs(
    user_id: UUID,
    session: SessionDep,
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=100),
    p: Principal = require("user:view"),
) -> LoginLogPageOut:
    logs, total = await LoginLogs(session).of(user_id, Page(page, size))
    return {"items": [login_log_view(log) for log in logs], "total": total}


@router.get("/{user_id}/apps")
async def user_apps(
    user_id: UUID, session: SessionDep, p: Principal = require("user:view")
) -> list[AppOut]:
    user = await get_person(session, user_id)
    apps = await AppCatalog(session, p.actor).external()
    # 停用了的应用也列出来（界面标「已停用」），前提是他有权用
    usable = await AppEnablement.on(session).accessible(user, apps, include_disabled_apps=True)
    return [app_view(a) for a in apps if a.uuid in usable]


@router.get("/{user_id}/data")
async def user_data(
    user_id: UUID,
    session: SessionDep,
    page: int = Query(1, ge=1),
    size: int = Query(50, ge=1, le=200),
    p: Principal = require("grant:view"),
) -> UserDataOut:
    """他能访问的数据（分页）；types 是整类授权（「全部 xx」）。用户详情「权限」分页用。"""
    user = await get_person(session, user_id)
    return await DataPermissions(session).of_user(user, Page(page, size))


class AppPermissionsOut(AuthzOut):
    app: AppOut


class RoleSourceOut(TypedDict):
    """一个有效角色，和它从哪来（直接授权、部门、岗位）。"""

    id: str
    name: str
    code: str
    app: str
    sources: list[str]


class EffectivePermissionsOut(TypedDict):
    roles: list[RoleSourceOut]
    apps: list[AppPermissionsOut]
    grants: SubjectGrantsOut


@router.get("/{user_id}/effective")
async def effective(
    user_id: UUID, session: SessionDep, p: Principal = require("grant:view")
) -> EffectivePermissionsOut:
    """有效权限：角色及来源、各应用的操作码与菜单（用户详情「权限」分页）。数据权限见 /data。"""
    user = await get_person(session, user_id)
    calc = EffectivePermissions(session)
    eff = await calc.roles(user)
    apps = {a.uuid: a for a in await AppCatalog(session, p.actor).list()}
    roles: list[RoleSourceOut] = [
        {
            "id": str(e.role.uuid),
            "name": e.role.name,
            "code": e.role.code,
            "app": apps[e.role.app_uuid].name,
            "sources": [s.label for s in e.sources],
        }
        for e in eff.values()
    ]
    snaps = await calc.snapshots(user, list(apps.values()), roles=eff)
    per_app: list[AppPermissionsOut] = [
        {"app": app_view(a), **snaps[a.uuid].to_dict()}
        for a in apps.values()
        if a.is_builtin or snaps[a.uuid].can_access
    ]
    grants = await GrantService(session, p.actor).of_subject("user", user.uuid)
    return {"roles": roles, "apps": per_app, "grants": grants}
