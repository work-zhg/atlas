from __future__ import annotations

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..db.models import App, Role
from .spec import CatalogSpec, MenuSpec, OperationSpec, RoleSpec

__all__ = ["BUILTIN", "SUPER_ROLE_CODE", "super_role_uuid", "uc_app", "uc_app_uuid"]


UC_APP_NAME = "用户中心"
SUPER_ROLE_CODE = "UC_SUPER"


OPERATIONS: list[tuple[str, str, str]] = [
    ("组织架构", "org:view", "查看组织架构"),
    ("组织架构", "org:manage", "管理部门（新建 / 编辑 / 删除 / 调整成员）"),
    ("用户", "user:view", "查看用户"),
    ("用户", "user:create", "新建用户"),
    ("用户", "user:edit", "编辑用户"),
    ("用户", "user:disable", "停用 / 启用 / 解锁"),
    ("用户", "user:reset_pwd", "重置密码"),
    ("权限", "grant:view", "查看授权"),
    ("权限", "grant:manage", "授权 / 撤销（岗位、角色 → 用户、组织）"),
    ("权限", "position:view", "查看岗位"),
    ("权限", "position:manage", "管理岗位"),
    ("权限", "role:view", "查看角色"),
    ("权限", "role:manage", "管理角色（新建 / 编辑操作与菜单 / 删除）"),
    ("数据权限", "data:view", "查看全部数据的权限（只读）"),
    ("数据权限", "data:type_grant", "数据编码级授权（某编码下全部数据）"),
]

MENUS: list[tuple[str, str, str, str, bool]] = [
    ("org", "组织架构", "🏢", "/org", False),
    ("users", "用户管理", "👤", "/users", False),
    ("grants", "权限管理", "🛂", "/grants", True),
]


_ALL_OPS = tuple(code for _, code, _ in OPERATIONS)


def _of_modules(*modules: str) -> tuple[str, ...]:
    return tuple(code for module, code, _ in OPERATIONS if module in modules)


ROLES = (
    RoleSpec(
        SUPER_ROLE_CODE,
        "超级管理员",
        "本租户的全部操作",
        _ALL_OPS,
        ("org", "users"),
    ),
    RoleSpec(
        "UC_USER_ADMIN",
        "用户管理员",
        "维护组织、用户与岗位，可为用户和组织授权；不能动超级管理员",
        (
            *_of_modules("组织架构", "用户"),
            "grant:view",
            "grant:manage",
            "position:view",
            "position:manage",
            "role:view",
        ),
        ("org", "users"),
    ),
    RoleSpec(
        "UC_AUDITOR",
        "审计员",
        "只读：组织、用户、授权与全部数据权限",
        ("org:view", "user:view", "grant:view", "data:view"),
        ("org", "users"),
    ),
)


BUILTIN = CatalogSpec(
    name=UC_APP_NAME,
    icon="👥",
    description="本系统 · 内置应用",
    operations=tuple(OperationSpec(*o) for o in OPERATIONS),
    menus=tuple(MenuSpec(*m) for m in MENUS),
    roles=ROLES,
    builtin=True,
)


async def uc_app(session: AsyncSession) -> App:
    return (await session.execute(select(App).where(App.is_builtin.is_(True)))).scalar_one()


async def uc_app_uuid(session: AsyncSession) -> UUID:
    return (await uc_app(session)).uuid


async def super_role_uuid(session: AsyncSession) -> UUID | None:
    return await session.scalar(
        select(Role.uuid).where(Role.code == SUPER_ROLE_CODE, Role.tenant_uuid.is_(None))
    )
