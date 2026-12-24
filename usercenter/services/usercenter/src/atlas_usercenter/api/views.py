"""ORM → JSON。所有对外的 id 都是逻辑主键 uuid，自增 id 不出现在接口里。"""

from __future__ import annotations

from typing import TypedDict

from atlas_base import iso

from ..common import person_status
from ..db.models import App, Credential, DataType, LoginLog, Menu, Operation, Role, User
from ..directory.people import UserBrief
from ..states import CatalogSource, ManagerSource, MenuType, PersonStatus, Status, UserType

__all__ = [
    "app_view",
    "data_type_view",
    "menu_view",
    "op_view",
    "role_view",
    "user_view",
]


class ManagerOut(UserBrief):
    """直属上级。"""

    source: ManagerSource | None


class UserOut(TypedDict):
    id: str
    user_type: UserType
    account: str
    name: str
    email: str | None
    phone: str | None
    dept_id: str | None
    external_ref: str | None
    description: str | None
    status: PersonStatus
    must_change_password: bool
    last_login_at: str | None
    created_at: str
    disabled_reason: str | None
    version: int


def user_view(u: User, cred: Credential | None) -> UserOut:
    return {
        "id": str(u.uuid),
        "user_type": UserType(u.user_type),
        "account": u.account,
        "name": u.name,
        "email": u.email,
        "phone": u.phone,
        "dept_id": str(u.dept_uuid) if u.dept_uuid else None,
        "external_ref": u.external_ref,
        "description": u.description,
        "status": person_status(u, cred),
        "must_change_password": bool(
            cred and cred.must_change_password and u.activated_at is not None
        ),
        "last_login_at": iso(u.last_login_at),
        "created_at": iso(u.created_at),
        "disabled_reason": u.disabled_reason,
        "version": u.version,
    }


class LoginLogOut(TypedDict):
    time: str
    ip: str | None
    ok: bool
    reason: str | None
    app: str | None


def login_log_view(log: LoginLog) -> LoginLogOut:
    #: app = 经开放接口校验密码时的调用方应用；用户中心统一登录为空
    return {
        "time": iso(log.occurred_at),
        "ip": log.ip,
        "ok": log.ok,
        "reason": log.reason,
        "app": log.app_name,
    }


class AppOut(TypedDict):
    id: str
    name: str
    code: str | None
    icon: str | None
    description: str | None
    app_key: str | None
    secret_tail: str | None
    status: Status
    is_builtin: bool
    system_only: bool
    home_url: str | None
    tenant_admin_role_id: str | None
    created_at: str
    version: int


def app_view(a: App) -> AppOut:
    return {
        "id": str(a.uuid),
        "name": a.name,
        "code": a.code,
        "icon": a.icon,
        "description": a.description,
        "app_key": a.app_key,
        "secret_tail": a.secret_tail,
        "status": Status(a.status),
        "is_builtin": a.is_builtin,
        "system_only": a.system_only,
        "home_url": a.home_url,
        #: 给租户开通本应用时授给首个管理员的内置角色；空 = 不授
        "tenant_admin_role_id": str(a.tenant_admin_role_uuid) if a.tenant_admin_role_uuid else None,
        "created_at": iso(a.created_at),
        "version": a.version,
    }


class OperationOut(TypedDict):
    id: str
    module: str
    code: str
    name: str
    source: CatalogSource


def op_view(o: Operation) -> OperationOut:
    return {
        "id": str(o.uuid),
        "module": o.module,
        "code": o.code,
        "name": o.name,
        "source": CatalogSource(o.source),
    }


class MenuOut(TypedDict):
    id: str
    parent_id: str | None
    type: MenuType
    code: str
    name: str
    icon: str | None
    path: str | None
    is_public: bool
    sort: int
    source: CatalogSource


def menu_view(m: Menu) -> MenuOut:
    return {
        "id": str(m.uuid),
        "parent_id": str(m.parent_uuid) if m.parent_uuid else None,
        "type": MenuType(m.type),
        "code": m.code,
        "name": m.name,
        "icon": m.icon,
        "path": m.path,
        "is_public": m.is_public,
        "sort": m.sort,
        "source": CatalogSource(m.source),
    }


class OperationRow(OperationOut):
    #: 绑了这个操作码的角色名
    roles: list[str]


class MenuRow(MenuOut):
    #: 绑了这个菜单的角色有几个
    role_count: int


class RoleOut(TypedDict):
    id: str
    app_id: str
    code: str
    name: str
    description: str | None
    is_builtin: bool
    shared: bool
    version: int


def role_view(r: Role) -> RoleOut:
    return {
        "id": str(r.uuid),
        "app_id": str(r.app_uuid),
        "code": r.code,
        "name": r.name,
        "description": r.description,
        "is_builtin": r.is_builtin,
        #: 应用内置（所有租户共用，运营中心维护）；否则是本租户自定义的
        "shared": r.tenant_uuid is None,
        "version": r.version,
    }


class RoleDetailOut(RoleOut):
    operation_ids: list[str]
    menu_ids: list[str]


class DataTypeOut(TypedDict):
    id: str
    app_id: str
    code: str
    name: str
    description: str | None


def data_type_view(d: DataType) -> DataTypeOut:
    return {
        "id": str(d.uuid),
        "app_id": str(d.app_uuid),
        "code": d.code,
        "name": d.name,
        "description": d.description,
    }


class DataTypeRow(DataTypeOut):
    #: 用这个编码登记了多少条数据
    data_count: int
