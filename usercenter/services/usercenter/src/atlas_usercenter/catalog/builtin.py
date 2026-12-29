from __future__ import annotations

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..db.models import App, Role
from ..i18n import t
from .spec import CatalogSpec, MenuSpec, OperationSpec, RoleSpec

__all__ = ["BUILTIN", "SUPER_ROLE_CODE", "super_role_uuid", "uc_app", "uc_app_uuid"]


UC_APP_NAME = t("builtin.app")
SUPER_ROLE_CODE = "UC_SUPER"


OPERATIONS: list[tuple[str, str, str]] = [
    (t("builtin.org"), "org:view", t("builtin.orgView")),
    (t("builtin.org"), "org:manage", t("builtin.orgManage")),
    (t("builtin.user"), "user:view", t("builtin.userView")),
    (t("builtin.user"), "user:create", t("builtin.userCreate")),
    (t("builtin.user"), "user:edit", t("builtin.userEdit")),
    (t("builtin.user"), "user:disable", t("builtin.userDisable")),
    (t("builtin.user"), "user:reset_pwd", t("builtin.userResetPassword")),
    (t("builtin.grant"), "grant:view", t("builtin.grantView")),
    (t("builtin.grant"), "grant:manage", t("builtin.grantManage")),
    (t("builtin.grant"), "position:view", t("builtin.positionView")),
    (t("builtin.grant"), "position:manage", t("builtin.positionManage")),
    (t("builtin.grant"), "role:view", t("builtin.roleView")),
    (t("builtin.grant"), "role:manage", t("builtin.roleManage")),
    (t("builtin.data"), "data:view", t("builtin.dataView")),
    (t("builtin.data"), "data:type_grant", t("builtin.dataTypeGrant")),
]

MENUS: list[tuple[str, str, str, str, bool]] = [
    ("org", t("builtin.org"), "🏢", "/org", False),
    ("users", t("builtin.menuUsers"), "👤", "/users", False),
    ("grants", t("builtin.menuGrants"), "🛂", "/grants", True),
]


_ALL_OPS = tuple(code for _, code, _ in OPERATIONS)


def _of_modules(*modules: str) -> tuple[str, ...]:
    return tuple(code for module, code, _ in OPERATIONS if module in modules)


ROLES = (
    RoleSpec(
        SUPER_ROLE_CODE,
        t("builtin.superRole"),
        t("builtin.superRoleAbout"),
        _ALL_OPS,
        ("org", "users"),
    ),
    RoleSpec(
        "UC_USER_ADMIN",
        t("builtin.userAdminRole"),
        t("builtin.userAdminRoleAbout"),
        (
            *_of_modules(t("builtin.org"), t("builtin.user")),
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
        t("builtin.auditorRole"),
        t("builtin.auditorRoleAbout"),
        ("org:view", "user:view", "grant:view", "data:view"),
        ("org", "users"),
    ),
)


BUILTIN = CatalogSpec(
    name=UC_APP_NAME,
    icon="👥",
    description=t("builtin.appAbout"),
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
