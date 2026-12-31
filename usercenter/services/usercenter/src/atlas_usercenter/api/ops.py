from __future__ import annotations

from datetime import datetime
from typing import Annotated, TypedDict
from uuid import UUID

from atlas_base import iso
from fastapi import APIRouter, Depends, Query, Response
from pydantic import BaseModel, SecretStr
from sqlalchemy.ext.asyncio import AsyncSession

from ..authz.effective import EffectivePermissions, RoleUsageNumbers
from ..catalog.apps import AppCatalog, AppCounts, RolesAffectedOut
from ..catalog.codes import Names
from ..catalog.enablement import AppEnablement
from ..catalog.roles import RoleService
from ..catalog.spec import CatalogSpec, DataTypeSpec, OperationSpec, RoleSpec
from ..catalog.sync import CatalogSync
from ..catalog.type_access import TypeAccess
from ..dataperm.objects import DataObjects
from ..db.models import Tenant
from ..directory.lookup import active_counts
from ..kernel.tenancy import platform_scope, set_catalog
from ..provisioning.service import TenantProvisioning
from ..provisioning.spec import AdminSpec, TenantSpec
from ..states import MenuType, Status, TenantStatus
from ..tenants.directory import TenantCounts, TenantDirectory, TenantState, find_by_code
from .apps import IdsBody, RoleCreate, RoleUpdate
from .deps import OpsDep, SessionDep, SettingsDep
from .views import (
    AppOut,
    DataTypeOut,
    DataTypeRow,
    MenuOut,
    MenuRow,
    OperationOut,
    OperationRow,
    RoleDetailOut,
    RoleOut,
    app_view,
    data_type_view,
    menu_view,
    op_view,
    role_view,
)

router = APIRouter(prefix="/ops/v1", tags=["ops"])


async def _catalog(session: SessionDep, _actor: OpsDep) -> AsyncSession:
    set_catalog(session)
    return session


CatalogDep = Annotated[AsyncSession, Depends(_catalog)]


class AdminIn(BaseModel):
    account: str
    name: str
    email: str | None = None
    password: SecretStr | None = None


class TenantCreate(BaseModel):
    uuid: UUID
    code: str
    name: str
    admin: AdminIn
    max_users: int | None = None
    expires_at: datetime | None = None
    blocked_apps: list[str] = []


class TenantUpdate(BaseModel):
    name: str | None = None
    max_users: int | None = None
    expires_at: datetime | None = None


class AppSwitch(BaseModel):
    enabled: bool


class Translatable(BaseModel):
    """translations：别的语言的名字，{"en-US": {"name": …}}；没有的显示中文。"""

    translations: Names | None = None


class AppCreate(Translatable):
    name: str
    code: str | None = None
    description: str | None = None
    icon: str | None = None
    home_url: str | None = None
    system_only: bool = False


class AppUpdate(Translatable):
    name: str | None = None
    code: str | None = None
    description: str | None = None
    icon: str | None = None
    home_url: str | None = None
    system_only: bool | None = None
    tenant_admin_role_id: UUID | None = None
    version: int | None = None


class OpCreate(Translatable):
    module: str
    code: str
    name: str


class OpUpdate(Translatable):
    module: str | None = None
    name: str | None = None


class MenuCreate(Translatable):
    type: MenuType
    code: str
    name: str
    icon: str | None = None
    path: str | None = None
    is_public: bool = False
    parent_id: UUID | None = None


class MenuUpdate(Translatable):
    name: str | None = None
    icon: str | None = None
    path: str | None = None
    is_public: bool | None = None
    parent_id: UUID | None = None


class DataTypeCreate(Translatable):
    code: str
    name: str
    description: str | None = None
    readers: list[str] = []


class DataTypeUpdate(Translatable):
    name: str | None = None
    description: str | None = None
    readers: list[str] | None = None


class TenantOut(TypedDict):
    id: str
    code: str
    name: str
    status: TenantStatus
    usable: bool
    max_users: int | None
    expires_at: str | None
    is_system: bool
    created_at: str
    version: int
    admin_id: str | None


def tenant_view(t: Tenant) -> TenantOut:
    return {
        "id": str(t.uuid),
        "code": t.code,
        "name": t.name,
        "status": TenantStatus(t.status),
        "usable": t.usable(),
        "max_users": t.max_users,
        "expires_at": iso(t.expires_at),
        "is_system": t.is_system,
        "created_at": iso(t.created_at),
        "version": t.version,
        "admin_id": str(t.admin_uuid) if t.admin_uuid else None,
    }


class TenantRow(TenantOut):
    users: int


@router.get("/tenants")
async def list_tenants(session: SessionDep, actor: OpsDep) -> list[TenantRow]:
    """全部租户：只给运营中心的后台整批处理（逐个补建、找系统租户）。页面用 /tenants/search。"""
    users = await active_counts(session)
    return [
        {**tenant_view(t), "users": users.get(t.uuid, 0)}
        for t in await TenantDirectory(session, actor).all()
    ]


class TenantPageOut(TypedDict):
    data: list[TenantRow]
    total: int
    counts: TenantCounts


@router.get("/tenants/search")
async def search_tenants(
    session: SessionDep,
    actor: OpsDep,
    q: Annotated[str, Query(max_length=100)] = "",
    state: TenantState = TenantState.ALL,
    ids: Annotated[list[UUID] | None, Query(max_length=200)] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> TenantPageOut:
    """一页租户；ids 给了就只在这几个里找（按 id 取名字）。counts 是各筛选的个数。"""
    rows, total, counts = await TenantDirectory(session, actor).search(
        q=q, state=state, ids=ids, limit=limit, offset=offset
    )
    users = await active_counts(session, [t.uuid for t in rows])
    return {
        "data": [{**tenant_view(t), "users": users.get(t.uuid, 0)} for t in rows],
        "total": total,
        "counts": counts,
    }


@router.get("/tenants/expired")
async def expired_tenants(session: SessionDep, actor: OpsDep) -> list[TenantOut]:
    """已过到期时间、但还没停用的租户：运营中心据此发起停用。"""
    return [tenant_view(t) for t in await TenantDirectory(session, actor).expired()]


class TenantAdminOut(TypedDict):
    id: str
    account: str
    name: str


class TenantCreatedOut(TypedDict):
    tenant: TenantOut
    admin: TenantAdminOut
    temp_password: str | None


@router.post("/tenants", status_code=201)
async def create_tenant(
    body: TenantCreate,
    response: Response,
    session: SessionDep,
    settings: SettingsDep,
    actor: OpsDep,
) -> TenantCreatedOut:
    """建租户、根部门与首个租户超级管理员。临时密码只在响应里出现。

    应用默认都能用，只停掉 blocked_apps 里的；能用的应用设了企业管理员角色的，一起授给首个管理员。

    已经建过（同一个 uuid 重做）→ 200；首个管理员还没登录过就重发临时密码，登录过为 null。
    带了首个管理员的密码（自助注册）→ 用它，临时密码为 null；密码不合规 422。
    """
    password = body.admin.password
    opened = await TenantProvisioning(session, actor, settings).open(
        TenantSpec(
            uuid=body.uuid,
            code=body.code,
            name=body.name,
            admin=AdminSpec(
                account=body.admin.account,
                name=body.admin.name,
                email=body.admin.email,
                password=password.get_secret_value() if password else None,
            ),
            max_users=body.max_users,
            expires_at=body.expires_at,
            blocked_apps=tuple(body.blocked_apps),
        )
    )
    if not opened.created:
        response.status_code = 200
    return {
        "tenant": tenant_view(opened.tenant),
        "admin": {
            "id": str(opened.admin.uuid),
            "account": opened.admin.account,
            "name": opened.admin.name,
        },
        "temp_password": opened.temp_password,
    }


@router.get("/tenant-codes/{code}")
async def tenant_code_taken(code: str, session: SessionDep, _actor: OpsDep) -> dict[str, bool]:
    """企业代码有没有被占用（自助注册填表时问）。只回答是或否，不带出这个租户的任何信息。"""
    with platform_scope(session):
        return {"taken": await find_by_code(session, code) is not None}


@router.get("/tenants/{tenant_id}")
async def get_tenant(tenant_id: UUID, session: SessionDep, actor: OpsDep) -> TenantRow:
    t = await TenantDirectory(session, actor).get(tenant_id)
    users = (await active_counts(session, [t.uuid])).get(t.uuid, 0)
    return {**tenant_view(t), "users": users}


@router.patch("/tenants/{tenant_id}")
async def update_tenant(
    tenant_id: UUID, body: TenantUpdate, session: SessionDep, actor: OpsDep
) -> TenantOut:
    data = body.model_dump(exclude_unset=True)
    return tenant_view(await TenantDirectory(session, actor).update(tenant_id, data))


@router.post("/tenants/{tenant_id}/block")
async def block_tenant(
    tenant_id: UUID, session: SessionDep, settings: SettingsDep, actor: OpsDep
) -> TenantOut:
    """挡住入口：登录、网关校验、各系统调开放接口都被拒。在跑的后台工作由各系统挂起。"""
    return tenant_view(await TenantProvisioning(session, actor, settings).block(tenant_id))


@router.post("/tenants/{tenant_id}/unblock")
async def unblock_tenant(tenant_id: UUID, session: SessionDep, actor: OpsDep) -> TenantOut:
    return tenant_view(await TenantDirectory(session, actor).unblock(tenant_id))


class TenantDeletedOut(TypedDict):
    deleted: dict[str, int]
    remaining: bool


@router.delete("/tenants/{tenant_id}")
async def delete_tenant(
    tenant_id: UUID, session: SessionDep, settings: SettingsDep, actor: OpsDep
) -> TenantDeletedOut:
    """删除租户的全部数据，租户本身标成已关闭：还查得到，企业代码让出来给别的企业用。

    只删已停用的；已经关闭了也返回成功（幂等）。
    """
    deleted = await TenantProvisioning(session, actor, settings).purge(tenant_id)
    return {"deleted": deleted, "remaining": False}


class AdminPasswordOut(TypedDict):
    admin: TenantAdminOut
    temp_password: str


@router.post("/tenants/{tenant_id}/admin-password")
async def reissue_admin_password(
    tenant_id: UUID, session: SessionDep, settings: SettingsDep, actor: OpsDep
) -> AdminPasswordOut:
    """补发首个管理员的临时密码（旧的作废）。他登录过之后拒绝。"""
    admin, temp = await TenantProvisioning(session, actor, settings).reissue_password(tenant_id)
    return {
        "admin": {"id": str(admin.uuid), "account": admin.account, "name": admin.name},
        "temp_password": temp,
    }


class AppBriefOut(TypedDict):
    id: str
    name: str
    code: str | None
    icon: str | None
    status: Status


class TenantAppSwitchOut(TypedDict):
    app: AppBriefOut
    enabled: bool


@router.get("/tenants/{tenant_id}/apps")
async def tenant_apps(
    tenant_id: UUID, session: SessionDep, actor: OpsDep
) -> list[TenantAppSwitchOut]:
    """这个租户的每个应用能不能用。没停过的都能用；只给系统租户的应用，别的租户看不到。"""
    return [
        {
            "app": {
                "id": str(a.uuid),
                "name": a.said("name"),
                "code": a.code,
                "icon": a.icon,
                "status": Status(a.status),
            },
            "enabled": enabled,
        }
        for a, enabled in await AppEnablement(session, actor).of_tenant(tenant_id)
    ]


@router.put("/tenants/{tenant_id}/apps/{app_id}")
async def switch_app(
    tenant_id: UUID,
    app_id: UUID,
    body: AppSwitch,
    session: SessionDep,
    settings: SettingsDep,
    actor: OpsDep,
) -> dict[str, bool]:
    """停用、恢复一个租户的一个应用。"""
    await TenantProvisioning(session, actor, settings).switch_app(tenant_id, app_id, body.enabled)
    return {"ok": True}


class CatalogAppOut(AppOut, AppCounts):
    pass


class OpsAppOut(CatalogAppOut):
    tenants: int


@router.get("/apps")
async def list_apps(session: CatalogDep, actor: OpsDep) -> list[OpsAppOut]:
    svc = AppCatalog(session, actor)
    apps = await svc.list()
    using = await AppEnablement.on(session).tenants_using(apps)
    counts = await svc.counts(a.uuid for a in apps)
    return [{**app_view(a), **counts[a.uuid], "tenants": using[a.uuid]} for a in apps]


class AppSecretOut(TypedDict):
    app: AppOut
    app_secret: str


@router.post("/apps", status_code=201)
async def create_app(body: AppCreate, session: CatalogDep, actor: OpsDep) -> AppSecretOut:
    """接入应用。接入后每个租户都能用；哪家不能用，用 PUT /tenants/{id}/apps/{app_id} 停掉。"""
    app, secret = await AppCatalog(session, actor).create(
        body.name,
        body.description,
        body.icon,
        body.code,
        body.home_url,
        body.system_only,
        body.translations,
    )
    return {"app": app_view(app), "app_secret": secret}


@router.get("/apps/{app_id}")
async def get_app(app_id: UUID, session: CatalogDep, actor: OpsDep) -> OpsAppOut:
    svc = AppCatalog(session, actor)
    app = await svc.get(app_id)
    using = await AppEnablement.on(session).tenants_using([app])
    return {**app_view(app), **await svc.counts_of(app_id), "tenants": using[app_id]}


@router.patch("/apps/{app_id}")
async def update_app(
    app_id: UUID, body: AppUpdate, session: CatalogDep, settings: SettingsDep, actor: OpsDep
) -> AppOut:
    """改应用的资料。换了企业管理员角色，就授给每家能用它的企业的首个管理员。"""
    data = body.model_dump(exclude_unset=True)
    version = data.pop("version", None)
    svc = AppCatalog(session, actor)
    before = (await svc.get(app_id)).tenant_admin_role_uuid
    app = await svc.update(app_id, data, version)
    if app.tenant_admin_role_uuid != before:
        await TenantProvisioning(session, actor, settings).grant_admins(app)
    return app_view(app)


@router.post("/apps/{app_id}/disable")
async def disable_app(app_id: UUID, session: CatalogDep, actor: OpsDep) -> AppOut:
    return app_view(await AppCatalog(session, actor).set_status(app_id, False))


@router.post("/apps/{app_id}/enable")
async def enable_app(app_id: UUID, session: CatalogDep, actor: OpsDep) -> AppOut:
    return app_view(await AppCatalog(session, actor).set_status(app_id, True))


@router.post("/apps/{app_id}/rotate-secret")
async def rotate_secret(app_id: UUID, session: CatalogDep, actor: OpsDep) -> AppSecretOut:
    app, secret = await AppCatalog(session, actor).rotate_secret(app_id)
    return {"app": app_view(app), "app_secret": secret}


class OpsRoleCreate(RoleCreate):
    system_only: bool = False


class OpsRoleUpdate(RoleUpdate):
    system_only: bool | None = None


class CatalogOp(Translatable):
    module: str
    code: str
    name: str


class CatalogDataType(Translatable):
    code: str
    name: str
    description: str | None = None
    readers: list[str] | None = None


class CatalogRole(Translatable):
    code: str
    name: str
    description: str | None = None
    operations: list[str] = []
    system_only: bool = False


class CatalogIn(Translatable):
    name: str
    description: str | None = None
    icon: str | None = None
    home_url: str | None = None
    system_only: bool = False
    operations: list[CatalogOp] = []
    data_types: list[CatalogDataType] = []
    roles: list[CatalogRole] = []


@router.put("/catalog/apps/{code}")
async def sync_catalog(
    code: str, body: CatalogIn, session: CatalogDep, actor: OpsDep
) -> CatalogAppOut:
    """按编码把一个应用的目录写成声明的样子：没有就建，名字不同就改，没声明的不删。幂等。

    运营中心启动时用它同步自己的目录（应用 opscenter、每个模块的数据编码、操作码、内置角色）。
    """
    app = await CatalogSync(session, actor).apply(
        CatalogSpec(
            name=body.name,
            code=code,
            description=body.description,
            icon=body.icon,
            home_url=body.home_url,
            system_only=body.system_only,
            operations=tuple(
                OperationSpec(o.module, o.code, o.name, o.translations) for o in body.operations
            ),
            data_types=tuple(
                DataTypeSpec(
                    d.code,
                    d.name,
                    d.description,
                    d.translations,
                    tuple(d.readers) if d.readers is not None else None,
                )
                for d in body.data_types
            ),
            roles=tuple(
                RoleSpec(
                    r.code,
                    r.name,
                    r.description,
                    tuple(r.operations),
                    translations=r.translations,
                    system_only=r.system_only,
                )
                for r in body.roles
            ),
            translations=body.translations,
        )
    )
    return {**app_view(app), **await AppCatalog(session, actor).counts_of(app.uuid)}


@router.get("/apps/{app_id}/operations")
async def list_ops(app_id: UUID, session: CatalogDep, actor: OpsDep) -> list[OperationRow]:
    """roles：绑了这个操作码的应用内置角色（租户自定义的角色看不到）。"""
    svc = AppCatalog(session, actor)
    ops = await svc.operations(app_id)
    roles = await svc.op_roles(o.uuid for o in ops)
    return [{**op_view(o), "roles": roles.get(o.uuid, [])} for o in ops]


@router.post("/apps/{app_id}/operations", status_code=201)
async def create_op(
    app_id: UUID, body: OpCreate, session: CatalogDep, actor: OpsDep
) -> OperationRow:
    op = await AppCatalog(session, actor).create_operation(
        app_id, body.module, body.code, body.name, body.translations
    )
    return {**op_view(op), "roles": []}


@router.patch("/operations/{op_id}")
async def update_op(
    op_id: UUID, body: OpUpdate, session: CatalogDep, actor: OpsDep
) -> OperationOut:
    svc = AppCatalog(session, actor)
    return op_view(await svc.update_operation(op_id, body.model_dump(exclude_unset=True)))


@router.delete("/operations/{op_id}")
async def delete_op(
    op_id: UUID, session: CatalogDep, actor: OpsDep, dry_run: bool = False
) -> RolesAffectedOut:
    """删除后各租户角色上的这个操作码一并去掉；roles 只列应用内置角色。"""
    return await AppCatalog(session, actor).delete_operation(op_id, dry_run)


@router.get("/apps/{app_id}/menus")
async def list_menus(app_id: UUID, session: CatalogDep, actor: OpsDep) -> list[MenuRow]:
    """role_count：绑了这个菜单的角色数（含各租户自定义的，只有数字）。"""
    svc = AppCatalog(session, actor)
    counts = await svc.menu_role_counts(app_id)
    return [{**menu_view(m), "role_count": counts.get(m.uuid, 0)} for m in await svc.menus(app_id)]


@router.post("/apps/{app_id}/menus", status_code=201)
async def create_menu(
    app_id: UUID, body: MenuCreate, session: CatalogDep, actor: OpsDep
) -> MenuRow:
    data = body.model_dump()
    data["parent_uuid"] = data.pop("parent_id")
    menu = await AppCatalog(session, actor).create_menu(app_id, data)
    return {**menu_view(menu), "role_count": 0}


@router.patch("/menus/{menu_id}")
async def update_menu(
    menu_id: UUID, body: MenuUpdate, session: CatalogDep, actor: OpsDep
) -> MenuOut:
    data = body.model_dump(exclude_unset=True)
    if "parent_id" in data:
        data["parent_uuid"] = data.pop("parent_id")
    return menu_view(await AppCatalog(session, actor).update_menu(menu_id, data))


@router.post("/menus/{menu_id}/move-up")
async def move_menu_up(menu_id: UUID, session: CatalogDep, actor: OpsDep) -> dict[str, bool]:
    await AppCatalog(session, actor).move_menu_up(menu_id)
    return {"ok": True}


@router.delete("/menus/{menu_id}")
async def delete_menu(
    menu_id: UUID, session: CatalogDep, actor: OpsDep, dry_run: bool = False
) -> RolesAffectedOut:
    return await AppCatalog(session, actor).delete_menu(menu_id, dry_run)


@router.get("/apps/{app_id}/data-types")
async def list_data_types(app_id: UUID, session: CatalogDep, actor: OpsDep) -> list[DataTypeRow]:
    """data_count：所有租户用这个编码登记的数据条数（只有数字）。"""
    svc = AppCatalog(session, actor)
    types = await svc.data_types(app_id)
    with platform_scope(session):
        counts = await DataObjects(session).counts_by_type(d.uuid for d in types)
    readers = await TypeAccess(session).readers(d.uuid for d in types)
    return [
        {**data_type_view(d), "data_count": counts.get(d.uuid, 0), "readers": readers[d.uuid]}
        for d in types
    ]


@router.post("/apps/{app_id}/data-types", status_code=201)
async def create_data_type(
    app_id: UUID, body: DataTypeCreate, session: CatalogDep, actor: OpsDep
) -> DataTypeRow:
    dt = await AppCatalog(session, actor).create_data_type(
        app_id, body.code, body.name, body.description, body.translations, body.readers
    )
    return {**data_type_view(dt), "data_count": 0, "readers": body.readers}


@router.patch("/data-types/{dt_id}")
async def update_data_type(
    dt_id: UUID, body: DataTypeUpdate, session: CatalogDep, actor: OpsDep
) -> DataTypeOut:
    svc = AppCatalog(session, actor)
    return data_type_view(await svc.update_data_type(dt_id, body.model_dump(exclude_unset=True)))


@router.delete("/data-types/{dt_id}")
async def delete_data_type(dt_id: UUID, session: CatalogDep, actor: OpsDep) -> dict[str, bool]:
    """还有任何租户的数据在用这个编码就拒绝。"""
    with platform_scope(session):
        in_use = (await DataObjects(session).counts_by_type([dt_id])).get(dt_id, 0)
    await AppCatalog(session, actor).delete_data_type(dt_id, in_use)
    return {"ok": True}


class OpsRoleOut(RoleOut):
    operation_count: int


@router.get("/apps/{app_id}/roles")
async def list_roles(app_id: UUID, session: CatalogDep, actor: OpsDep) -> list[OpsRoleOut]:
    """应用内置角色（所有租户共用）。租户自定义的角色不在这里。"""
    svc = RoleService(session, actor)
    roles = await svc.of_apps([app_id])
    ops = await svc.operations_of(r.uuid for r in roles)
    return [{**role_view(r), "operation_count": len(ops[r.uuid])} for r in roles]


@router.post("/apps/{app_id}/roles", status_code=201)
async def create_role(
    app_id: UUID, body: OpsRoleCreate, session: CatalogDep, actor: OpsDep
) -> RoleOut:
    role = await RoleService(session, actor).create(
        app_id,
        body.name,
        body.code,
        body.description,
        body.copy_from,
        body.translations,
        body.system_only,
    )
    return role_view(role)


@router.get("/roles/{role_id}")
async def get_role(role_id: UUID, session: CatalogDep, actor: OpsDep) -> RoleDetailOut:
    svc = RoleService(session, actor)
    r = await svc.get(role_id)
    return {
        **role_view(r),
        "operation_ids": [str(x) for x in await svc.operations(r.uuid)],
        "menu_ids": [str(x) for x in await svc.menus(r.uuid)],
    }


@router.patch("/roles/{role_id}")
async def update_role(
    role_id: UUID, body: OpsRoleUpdate, session: CatalogDep, actor: OpsDep
) -> RoleOut:
    svc = RoleService(session, actor)
    return role_view(await svc.update(role_id, body.model_dump(exclude_unset=True)))


@router.put("/roles/{role_id}/operations")
async def set_role_ops(role_id: UUID, body: IdsBody, session: CatalogDep, actor: OpsDep) -> RoleOut:
    return role_view(await RoleService(session, actor).set_operations(role_id, body.ids))


@router.put("/roles/{role_id}/menus")
async def set_role_menus(
    role_id: UUID, body: IdsBody, session: CatalogDep, actor: OpsDep
) -> RoleOut:
    return role_view(await RoleService(session, actor).set_menus(role_id, body.ids))


@router.delete("/roles/{role_id}")
async def delete_role(
    role_id: UUID, session: CatalogDep, actor: OpsDep, dry_run: bool = False
) -> RoleUsageNumbers:
    """各租户里这个角色的授权一并删除；影响面只给数字（几条授权、几个岗位）。"""
    svc = RoleService(session, actor)
    role = svc.mutable(await svc.get(role_id))
    with platform_scope(session):
        impact = await EffectivePermissions(session).usage_numbers(role)
    if not dry_run:
        await svc.delete(role, impact)
    return impact
