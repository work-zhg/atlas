"""内置应用（用户中心自身）的操作、菜单与内置角色。

★ 随版本发布：每次 `migrate` 后按编码幂等同步（source = builtin，界面只读），
  而不是写死在某个迁移里 —— 加一个操作码只需改这里。
★ 安全策略、审计日志两个模块本期不做，所以没有它们的操作与菜单（总体设计 §02）。
"""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from .db.models import App, Menu, Operation, Role, RoleMenu, RoleOperation
from .db.tenancy import platform_scope
from .states import CatalogSource, MenuType

__all__ = [
    "SUPER_ROLE_CODE",
    "UC_APP_NAME",
    "sync_builtin",
    "uc_app_uuid",
]

UC_APP_NAME = "用户中心"
SUPER_ROLE_CODE = "UC_SUPER"

#: (模块, 操作码, 名称)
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
    # ★ 数据编码级授权（「全部智能体 · Owner」这类）：权限体系本身的信任根，只给超级管理员。
    #   业务应用的角色里不再有「管理全部 xx」的操作码 —— 那属于数据权限领域
    ("数据权限", "data:type_grant", "数据编码级授权（某编码下全部数据）"),
]
# ★ 没有平台级操作码（租户隔离设计 §7）：租户目录、应用目录（应用、操作、菜单、数据编码、
#   应用内置角色）都归运营中心，经运营接口（api/ops.py）维护，不在任何租户的角色里。
#   原来的 app:manage、tenant:view、tenant:manage 由下次 sync_builtin 删掉。

#: (编码, 名称, 图标, 路由, 公共)
MENUS: list[tuple[str, str, str, str, bool]] = [
    ("org", "组织架构", "🏢", "/org", False),
    ("users", "用户管理", "👤", "/users", False),
    # ★ 公共菜单：人人都可能是某条数据的 Owner，至少要能进「数据授权」
    ("grants", "权限管理", "🛂", "/grants", True),
]

_ALL_OPS = [code for _, code, _ in OPERATIONS]
#: (编码, 名称, 说明, 操作码, 菜单编码)
ROLES: list[tuple[str, str, str, list[str], list[str]]] = [
    (
        SUPER_ROLE_CODE,
        "超级管理员",
        "本租户的全部操作",
        _ALL_OPS,
        ["org", "users"],
    ),
    (
        "UC_USER_ADMIN",
        "用户管理员",
        "维护组织、用户与岗位，可为用户和组织授权",
        # 逐个写明：加了操作码不会自动进来，要不要给这个角色由加的人决定
        [
            "org:view",
            "org:manage",
            "user:view",
            "user:create",
            "user:edit",
            "user:disable",
            "user:reset_pwd",
            "grant:view",
            "grant:manage",
            "position:view",
            "position:manage",
            "role:view",
        ],
        ["org", "users"],
    ),
    (
        "UC_AUDITOR",
        "审计员",
        "只读：组织、用户、授权与全部数据权限",
        ["org:view", "user:view", "grant:view", "data:view"],
        ["org", "users"],
    ),
]


async def uc_app_uuid(session: AsyncSession) -> UUID:
    app = (await session.execute(select(App).where(App.is_builtin.is_(True)))).scalar_one()
    return app.uuid


async def sync_builtin(session: AsyncSession) -> None:
    """用户中心自己的应用目录随版本发布（产品自带）；内置角色是应用内置角色（无租户，所有租户共用）。"""
    with platform_scope(session):
        await _sync(session)


async def _sync(session: AsyncSession) -> None:
    app = (await session.execute(select(App).where(App.is_builtin.is_(True)))).scalar_one_or_none()
    if app is None:
        app = App(
            name=UC_APP_NAME,
            icon="👥",
            description="本系统 · 内置应用",
            is_builtin=True,
        )
        session.add(app)
        await session.flush()

    ops = {
        o.code: o
        for o in (await session.scalars(select(Operation).where(Operation.app_uuid == app.uuid)))
    }
    for sort, (module, code, name) in enumerate(OPERATIONS):
        op = ops.pop(code, None)
        if op is None:
            session.add(
                Operation(
                    app_uuid=app.uuid,
                    module=module,
                    code=code,
                    name=name,
                    sort=sort,
                    source=CatalogSource.BUILTIN,
                )
            )
        else:
            op.module, op.name, op.sort, op.source = module, name, sort, "builtin"
    if ops:  # 代码里已经没有的
        await session.execute(
            delete(Operation).where(Operation.uuid.in_([o.uuid for o in ops.values()]))
        )

    menus = {
        m.code: m for m in (await session.scalars(select(Menu).where(Menu.app_uuid == app.uuid)))
    }
    for sort, (code, name, icon, path, public) in enumerate(MENUS):
        menu = menus.pop(code, None)
        if menu is None:
            session.add(
                Menu(
                    app_uuid=app.uuid,
                    type=MenuType.MENU,
                    code=code,
                    name=name,
                    icon=icon,
                    path=path,
                    is_public=public,
                    sort=sort,
                    source=CatalogSource.BUILTIN,
                )
            )
        else:
            menu.name, menu.icon, menu.path, menu.is_public, menu.sort = (
                name,
                icon,
                path,
                public,
                sort,
            )
            menu.source = CatalogSource.BUILTIN
    if menus:
        await session.execute(delete(Menu).where(Menu.uuid.in_([m.uuid for m in menus.values()])))
    await session.flush()

    op_by_code = {
        o.code: o.uuid
        for o in await session.scalars(select(Operation).where(Operation.app_uuid == app.uuid))
    }
    menu_by_code = {
        m.code: m.uuid for m in await session.scalars(select(Menu).where(Menu.app_uuid == app.uuid))
    }
    roles = {
        r.code: r
        for r in await session.scalars(
            select(Role).where(Role.code.in_([r[0] for r in ROLES]), Role.tenant_uuid.is_(None))
        )
    }
    for code, name, desc, _ops, _menus in ROLES:
        role = roles.get(code)
        if role is None:
            role = roles[code] = Role(app_uuid=app.uuid, code=code)
            session.add(role)
        role.name, role.description, role.is_builtin = name, desc, True
    await session.flush()
    # 内置角色的操作与菜单锁定：每次按代码重置
    ids = [r.uuid for r in roles.values()]
    await session.execute(delete(RoleOperation).where(RoleOperation.role_uuid.in_(ids)))
    await session.execute(delete(RoleMenu).where(RoleMenu.role_uuid.in_(ids)))
    for code, _name, _desc, op_codes, menu_codes in ROLES:
        rid = roles[code].uuid
        session.add_all(
            RoleOperation(role_uuid=rid, operation_uuid=op_by_code[c]) for c in op_codes
        )
        session.add_all(RoleMenu(role_uuid=rid, menu_uuid=menu_by_code[c]) for c in menu_codes)
    await session.flush()
