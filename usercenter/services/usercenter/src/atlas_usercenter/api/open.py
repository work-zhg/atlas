from __future__ import annotations

from collections.abc import Sequence
from typing import Annotated, Any, Literal, TypedDict
from uuid import UUID

from atlas_base import iso, utcnow
from fastapi import APIRouter, Query, Response
from pydantic import BaseModel, Field

from .. import assembly
from ..authz.effective import AuthzOut, EffectivePermissions
from ..catalog.apps import AppCatalog
from ..catalog.enablement import AppEnablement
from ..common import Page
from ..dataperm.authority import GrantAuthority
from ..dataperm.grants import DataGrants, GrantsWrittenOut, GrantWrittenOut, ObjectGrants
from ..dataperm.level import GrantLevel, LevelName
from ..dataperm.read import (
    AccessibleDataOut,
    AccessiblePageOut,
    DataPermissions,
    HolderOut,
    LevelOut,
)
from ..dataperm.subjects import Subject
from ..dataperm.views import AclOut, AclSubjectType
from ..db.models import App, User
from ..directory.digital import DigitalEmployeeOut, digital_view
from ..directory.languages import Languages
from ..directory.lookup import get_person
from ..directory.people import People
from ..errors import Forbidden, Invalid, NotFound
from ..i18n import t
from ..kernel.audit import Actor
from ..provisioning.digital import CreatedDigital, DigitalGrants, DigitalRetirement
from ..settings import UCSettings
from ..states import ManagerSource, Status, TenantStatus, UserType
from .deps import CallerDep, CallingAppDep, ReadCallerDep, SessionDep, SettingsDep

router = APIRouter(prefix="/open/v1", tags=["open"])

BATCH_MAX = 500

type Uuids = Annotated[list[UUID], Field(max_length=BATCH_MAX)]
type DataIds = Annotated[list[str], Field(max_length=BATCH_MAX)]
type DataCodes = Annotated[list[str], Field(max_length=50)]


class GrantItem(BaseModel):
    permission: GrantLevel
    subject_type: AclSubjectType
    subject_id: UUID | None = None
    subject_account: str | None = None
    include_sub: bool = False


class DataBatchWrite(BaseModel):
    data_code: str
    data_id: str
    data_name: str | None = None
    grants: Annotated[list[GrantItem], Field(max_length=BATCH_MAX)]
    operator_id: UUID | None = None


class ObjectWrite(BaseModel):
    data_id: str
    data_name: str | None = None
    grants: Annotated[list[GrantItem], Field(max_length=BATCH_MAX)]


class ObjectsWrite(BaseModel):
    data_code: str
    objects: Annotated[list[ObjectWrite], Field(max_length=BATCH_MAX)]
    operator_id: UUID | None = None


class ObjectsDelete(BaseModel):
    data_code: str
    data_ids: DataIds


class AclRevoke(BaseModel):
    acl_ids: Uuids
    operator_id: UUID


class UsersBatch(BaseModel):
    ids: Uuids


class CheckBatch(BaseModel):
    data_code: str
    data_ids: DataIds
    user_id: UUID


class TypeBatch(BaseModel):
    data_codes: DataCodes
    user_id: UUID


class AccessibleBatch(BaseModel):
    data_codes: DataCodes
    user_ids: Uuids
    min: GrantLevel = "READ"


class AclBatch(BaseModel):
    data_code: str
    data_ids: DataIds


class OpenAclPatch(BaseModel):
    operator_id: UUID
    permission: GrantLevel | None = None
    include_sub: bool | None = None


class DataRename(BaseModel):
    data_code: str
    data_id: str
    data_name: str


class CheckBody(BaseModel):
    user_id: UUID
    permission: str


class DataWrite(BaseModel):
    data_code: str
    data_id: str
    data_name: str | None = None
    permission: GrantLevel
    subject_type: AclSubjectType
    subject_id: UUID | None = None
    subject_account: str | None = None
    include_sub: bool = False
    operator_id: UUID | None = None


class OpenUserOut(TypedDict):
    id: str
    user_type: UserType
    account: str
    name: str
    email: str | None
    status: Status
    dept_id: str | None
    owner_id: str | None
    locale: str
    timezone: str


def _user_brief(u: User, settings: UCSettings) -> OpenUserOut:
    return {
        "id": str(u.uuid),
        "user_type": UserType(u.user_type),
        "account": u.account,
        "name": u.name,
        "email": u.email,
        "status": Status(u.status),
        "dept_id": str(u.dept_uuid) if u.dept_uuid else None,
        "owner_id": str(u.owner_uuid) if u.owner_uuid else None,
        "locale": Languages(settings).of(u),
        "timezone": Languages.timezone_of(u),
    }


async def _source_app(session: SessionDep, u: User) -> App | None:
    if u.source_app_uuid is None:
        return None
    return (await AppCatalog(session, Actor.system()).by_ids([u.source_app_uuid])).get(
        u.source_app_uuid
    )


class OpenUserDept(TypedDict):
    id: str
    path: str


class OpenUserManager(TypedDict):
    id: str
    name: str
    account: str
    source: ManagerSource | None


class OpenUserInfoOut(TypedDict):
    id: str
    tenant_id: str
    user_type: UserType
    account: str
    name: str
    email: str | None
    status: Status
    dept: OpenUserDept | None
    owner_id: str | None
    source_app: str | None
    external_ref: str | None
    manager: OpenUserManager | None
    locale: str
    timezone: str


async def _user_info(session: SessionDep, u: User, settings: UCSettings) -> OpenUserInfoOut:
    org = assembly.org(session, Actor.system())
    dept = await org.get(u.dept_uuid) if u.dept_uuid else None
    manager, source = await org.manager_of(u)
    source_app = await _source_app(session, u)
    return {
        "id": str(u.uuid),
        "tenant_id": str(u.tenant_uuid),
        "user_type": UserType(u.user_type),
        "account": u.account,
        "name": u.name,
        "email": u.email,
        "status": Status(u.status),
        "dept": {
            "id": str(dept.uuid),
            "path": " / ".join((await org.path_names(dept))[1:]) or dept.name,
        }
        if dept
        else None,
        "owner_id": str(u.owner_uuid) if u.owner_uuid else None,
        "source_app": source_app.code if source_app else None,
        "external_ref": u.external_ref,
        "manager": {
            "id": str(manager.uuid),
            "name": manager.name,
            "account": manager.account,
            "source": source,
        }
        if manager
        else None,
        "locale": Languages(settings).of(u),
        "timezone": Languages.timezone_of(u),
    }


class OpenTenantOut(TypedDict):
    id: str
    code: str
    name: str
    status: TenantStatus
    is_system: bool
    admin_id: str | None


@router.get("/tenants")
async def tenants(app: CallingAppDep, session: SessionDep) -> list[OpenTenantOut]:
    """能用本应用的租户 —— 多租户应用据此知道要服务哪些租户（租户设计 §09）。

    默认都能用，停用了本应用的不在里面。
    is_system 标出系统租户。admin_id 是超级管理员：替每个租户登记数据的应用拿它当 Owner；
    还没设的是空。

    ★ 不用带租户：后台任务、部署命令就是来问有哪些租户的，手上还没有。
    ★ 只返回能用**本应用**的；租户内的任何数据都不在这里。
    """
    return [
        {
            "id": str(t.uuid),
            "code": t.code,
            "name": t.name,
            "status": TenantStatus(t.status),
            "is_system": t.is_system,
            "admin_id": str(t.admin_uuid) if t.admin_uuid else None,
        }
        for t in await AppEnablement.on(session).tenants_of(app)
    ]


@router.get("/users/by-account/{account}")
async def user_by_account(
    account: str, caller: CallerDep, session: SessionDep, settings: SettingsDep
) -> OpenUserInfoOut:
    return await _user_info(session, await People(session).by_account(account), settings)


@router.post("/users/batch")
async def users_batch(
    body: UsersBatch, caller: CallerDep, session: SessionDep, settings: SettingsDep
) -> list[OpenUserOut]:
    """按 id 取一批人（含已停用的、数字员工）：显示名字、按对方的语言发消息用。查不到的不在结果里。

    只有基本资料；要部门路径、直属上级的用 GET /users/{id}。
    """
    return [_user_brief(u, settings) for u in await People(session).by_ids(body.ids)]


class OpenPhoneOut(TypedDict):
    id: str
    phone: str | None


@router.post("/users/phones")
async def users_phones(
    body: UsersBatch, caller: CallerDep, session: SessionDep, settings: SettingsDep
) -> list[OpenPhoneOut]:
    """按 id 取一批人的手机号：只给系统参数 open.phone_apps 里的应用。

    只返回在用的员工，没填手机号的是 null；停用的、数字员工、查不到的不在结果里。
    """
    if caller.app.code not in settings.phone_apps:
        raise Forbidden("PHONE_NOT_ALLOWED", t("user.phoneNotAllowed", app_code=caller.app.code))
    return [
        {"id": str(u.uuid), "phone": u.phone or None}
        for u in await People(session).by_ids(body.ids)
        if u.status == Status.ACTIVE and u.user_type == UserType.HUMAN
    ]


@router.get("/users/{user_id}")
async def user_by_id(
    user_id: UUID, caller: CallerDep, session: SessionDep, settings: SettingsDep
) -> OpenUserInfoOut:
    return await _user_info(session, await get_person(session, user_id), settings)


class OpenUserPageOut(TypedDict):
    total: int
    items: list[OpenUserOut]


@router.get("/users")
async def list_users(
    caller: CallerDep,
    session: SessionDep,
    settings: SettingsDep,
    q: str | None = None,
    dept_id: UUID | None = None,
    include_sub: bool = True,
    types: str = "human",
    page: int = Query(1, ge=1),
    size: int = Query(50, ge=1, le=200),
) -> OpenUserPageOut:
    """选人：返回本租户的未停用用户（开通了应用就全员可用）。

    types：human（缺省）、digital，逗号分隔 —— 缺省只有人，已接入应用的选人器行为不变，
    想选数字员工的应用显式开启。按部门查询（dept_id）永远不返回数字员工。
    email、owner_id：代码仓库按邮箱给实例账号找候选成员、显示数字员工的所有者，一次取齐不逐个查。
    """
    wanted = {t.strip() for t in types.split(",") if t.strip()}
    if not wanted <= {"human", "digital"}:
        raise Invalid("VALIDATION_FAILED", t("user.typesInvalid"))
    dept = await assembly.org(session, Actor.system()).get(dept_id) if dept_id else None
    users, total = await People(session).search(
        q, types=wanted, dept=dept, include_sub=include_sub, page=Page(page, size)
    )
    return {
        "total": total,
        "items": [_user_brief(u, settings) for u in users],
    }


class DigitalCreate(BaseModel):
    external_ref: str
    name: str
    owner_id: UUID
    description: str | None = None


class DigitalPatch(BaseModel):
    name: str | None = None
    description: str | None = None
    owner_id: UUID | None = None


async def _digital_out(session: SessionDep, u: User) -> DigitalEmployeeOut:
    return digital_view(u, await _source_app(session, u))


@router.post("/digital-employees")
async def digital_create(
    body: DigitalCreate,
    caller: CallerDep,
    session: SessionDep,
    response: Response,
) -> DigitalEmployeeOut:
    """幂等：(调用应用, external_ref) 已有就返回已有的（200），否则新建（201）。"""
    user, created = await assembly.digital_employees(session, caller.actor()).ensure(
        caller.app,
        external_ref=body.external_ref,
        name=body.name,
        owner_uuid=body.owner_id,
        description=body.description,
    )
    response.status_code = 201 if created else 200
    return await _digital_out(session, user)


@router.get("/digital-employees")
async def digital_find(
    external_ref: str, caller: CallerDep, session: SessionDep
) -> DigitalEmployeeOut:
    """按外部引用查本应用建的数字员工（不确定是否已建成时先查，用于补偿）。"""
    user = await assembly.digital_employees(session, caller.actor()).find(caller.app, external_ref)
    if user is None:
        raise NotFound("DIGITAL_EMPLOYEE_NOT_FOUND", t("digital.notFound"))
    return await _digital_out(session, user)


@router.get("/digital-employees/created")
async def digital_created(
    app: CallingAppDep,
    session: SessionDep,
    after: UUID | None = None,
    size: int = Query(200, ge=1, le=BATCH_MAX),
) -> list[CreatedDigital]:
    """本应用建过的全部数字员工，按 id 从小到大。

    after 是上一页最后一个的 id，不足 size 个就是最后一页。

    ★ 跨企业，企业停用、没有开放本应用时也照给：只用来搬数据和清理，不用来判断权限。
    """
    return await DigitalRetirement(session, app).created(after=after, size=size)


@router.post("/digital-employees/granted")
async def digital_granted(
    body: UsersBatch, app: CallingAppDep, session: SessionDep
) -> dict[str, DigitalGrants]:
    """本应用建的数字员工各有哪些直接授给它的权限，包括别的应用授的。不是本应用建的不在结果里。

    ★ 跨企业，企业停用时也照给：只用来搬数据和清理，判断权限用 /data-permissions。
    """
    return await DigitalRetirement(session, app).granted(body.ids)


class DigitalRetiredOut(TypedDict):
    retired: bool


@router.delete("/digital-employees/{user_id}")
async def digital_retire(
    user_id: UUID, app: CallingAppDep, session: SessionDep
) -> DigitalRetiredOut:
    """注销本应用建的数字员工：删掉它和授给它的全部权限，不可逆。智能体归档请用停用。

    retired 为 false：已经停用，但它的 Git 账号还没有关掉，过一会儿再调一次。
    """
    return {"retired": await DigitalRetirement(session, app).retire(user_id)}


@router.get("/digital-employees/{user_id}")
async def digital_get(user_id: UUID, caller: CallerDep, session: SessionDep) -> DigitalEmployeeOut:
    return await _digital_out(
        session, await assembly.digital_employees(session, caller.actor()).get(user_id)
    )


@router.patch("/digital-employees/{user_id}")
async def digital_patch(
    user_id: UUID, body: DigitalPatch, caller: CallerDep, session: SessionDep
) -> DigitalEmployeeOut:
    user = await assembly.digital_employees(session, caller.actor()).update(
        caller.app, user_id, name=body.name, description=body.description, owner_uuid=body.owner_id
    )
    return await _digital_out(session, user)


@router.post("/digital-employees/{user_id}/disable")
async def digital_disable(
    user_id: UUID, caller: CallerDep, session: SessionDep
) -> DigitalEmployeeOut:
    user = await assembly.digital_employees(session, caller.actor()).set_status(
        caller.app, user_id, "disabled"
    )
    return await _digital_out(session, user)


@router.post("/digital-employees/{user_id}/enable")
async def digital_enable(
    user_id: UUID, caller: CallerDep, session: SessionDep
) -> DigitalEmployeeOut:
    user = await assembly.digital_employees(session, caller.actor()).set_status(
        caller.app, user_id, "active"
    )
    return await _digital_out(session, user)


class OpenDeptOut(TypedDict):
    id: str
    parent_id: str | None
    name: str
    leader_id: str | None


@router.get("/depts/tree")
async def depts(caller: CallerDep, session: SessionDep) -> list[OpenDeptOut]:
    return [
        {
            "id": str(d.uuid),
            "parent_id": str(d.parent_uuid) if d.parent_uuid else None,
            "name": d.name,
            "leader_id": str(d.leader_uuid) if d.leader_uuid else None,
        }
        for d in await People(session).depts()
    ]


class OpenAuthzUser(TypedDict):
    id: str
    account: str
    name: str
    status: Status
    tenant_id: str


class OpenAuthzOut(AuthzOut):
    user: OpenAuthzUser
    computed_at: str


@router.get("/users/{user_id}/authz")
async def authz(user_id: UUID, caller: ReadCallerDep, session: SessionDep) -> OpenAuthzOut:
    """★ 租户停用、到期时照常回答：can_access=false，角色、操作码、菜单都为空（无权限）。"""
    u = await get_person(session, user_id)
    snap = await EffectivePermissions(session).snapshot(u, caller.app)
    return {
        "user": {
            "id": str(u.uuid),
            "account": u.account,
            "name": u.name,
            "status": Status(u.status),
            "tenant_id": str(u.tenant_uuid),
        },
        **snap.to_dict(),
        "computed_at": iso(utcnow()),
    }


class PermissionCheckOut(TypedDict):
    allowed: bool
    roles: list[str]


@router.post("/authz/check")
async def check(body: CheckBody, caller: ReadCallerDep, session: SessionDep) -> PermissionCheckOut:
    u = await get_person(session, body.user_id)
    snap = await EffectivePermissions(session).snapshot(u, caller.app)
    return {"allowed": body.permission in snap.permissions, "roles": snap.roles}


async def _grants(
    session: SessionDep, items: Sequence[DataWrite | GrantItem]
) -> list[tuple[Any, Subject, bool]]:
    accounts = {
        g.subject_account.lower()
        for g in items
        if g.subject_type == "USER" and g.subject_id is None and g.subject_account
    }
    ids = await People(session).ids_of(accounts)
    out: list[tuple[Any, Subject, bool]] = []
    for g in items:
        subject_id = g.subject_id
        if g.subject_type == "DEPT":
            if subject_id is None:
                raise Invalid("VALIDATION_FAILED", t("grant.deptNeedsId"))
            out.append((g.permission, ("dept", subject_id), g.include_sub))
            continue
        if subject_id is None:
            if not g.subject_account:
                raise Invalid("VALIDATION_FAILED", t("grant.userNeedsId"))
            subject_id = ids.get(g.subject_account.lower())
            if subject_id is None:
                raise Invalid("SUBJECT_NOT_FOUND", t("user.notFound"))
        out.append((g.permission, ("user", subject_id), g.include_sub))
    return out


@router.post("/data-permissions", status_code=201)
async def data_write(body: DataWrite, caller: CallerDep, session: SessionDep) -> GrantWrittenOut:
    operator = await get_person(session, body.operator_id) if body.operator_id else None
    return await DataGrants(session, caller.actor()).write_one(
        GrantAuthority.of_app(caller.app, operator),
        data_code=body.data_code,
        data_id=body.data_id,
        data_name=body.data_name,
        grants=await _grants(session, [body]),
    )


@router.post("/data-permissions/batch", status_code=201)
async def data_write_batch(
    body: DataBatchWrite, caller: CallerDep, session: SessionDep
) -> GrantWrittenOut:
    """给一条数据一次写入多条授权（如新建团队时写入多名管理员与初始成员）。"""
    operator = await get_person(session, body.operator_id) if body.operator_id else None
    return await DataGrants(session, caller.actor()).write_one(
        GrantAuthority.of_app(caller.app, operator),
        data_code=body.data_code,
        data_id=body.data_id,
        data_name=body.data_name,
        grants=await _grants(session, body.grants),
    )


@router.post("/data-permissions/objects/batch", status_code=201)
async def data_write_objects(
    body: ObjectsWrite, caller: CallerDep, session: SessionDep
) -> GrantsWrittenOut:
    """给多条数据写授权，在一个事务里：有一条不合规就都不写。规则同 /batch。"""
    operator = await get_person(session, body.operator_id) if body.operator_id else None
    parsed = iter(await _grants(session, [g for o in body.objects for g in o.grants]))
    return await DataGrants(session, caller.actor()).write(
        GrantAuthority.of_app(caller.app, operator),
        data_code=body.data_code,
        objects=[
            ObjectGrants(o.data_id, o.data_name, [next(parsed) for _ in o.grants])
            for o in body.objects
        ],
    )


@router.post("/data-permissions/objects/delete")
async def data_delete_objects(
    body: ObjectsDelete, caller: CallerDep, session: SessionDep
) -> dict[str, int]:
    """清掉多条数据和它们的全部授权（没登记过的跳过）。"""
    return await DataGrants(session, caller.actor()).remove(
        caller.app, data_code=body.data_code, data_ids=body.data_ids
    )


class AclBatchOut(TypedDict):
    items: dict[str, list[AclOut]]


@router.post("/data-permissions/acl/batch")
async def data_acl_batch(body: AclBatch, caller: CallerDep, session: SessionDep) -> AclBatchOut:
    """多条数据各自的授权 → {items: {data_id: [授权]}}；还没登记的是空列表。"""
    items = await DataPermissions(session).acl_batch(
        caller.app, data_code=body.data_code, data_ids=body.data_ids
    )
    return {"items": items}


@router.post("/data-permissions/acl/revoke")
async def data_acl_revoke(
    body: AclRevoke, caller: CallerDep, session: SessionDep
) -> dict[str, int]:
    """收回多条授权（可以落在不同的数据上）。已经不在的跳过；有一条不能收就都不收。"""
    return await DataGrants(session, caller.actor()).revoke_many(
        GrantAuthority.of_app(caller.app, await get_person(session, body.operator_id)),
        body.acl_ids,
    )


@router.get("/data-permissions/acl")
async def data_acl(
    data_code: str, data_id: str, caller: CallerDep, session: SessionDep
) -> list[AclOut]:
    return await DataPermissions(session).acl(caller.app, data_code=data_code, data_id=data_id)


@router.patch("/data-permissions/acl/{acl_id}")
async def data_acl_patch(
    acl_id: UUID, body: OpenAclPatch, caller: CallerDep, session: SessionDep
) -> dict[str, bool]:
    await DataGrants(session, caller.actor()).change(
        GrantAuthority.of_app(caller.app, await get_person(session, body.operator_id)),
        acl_id,
        level=body.permission,
        include_sub=body.include_sub,
    )
    return {"ok": True}


@router.delete("/data-permissions/acl/{acl_id}")
async def data_acl_delete(
    acl_id: UUID, operator_id: UUID, caller: CallerDep, session: SessionDep
) -> dict[str, bool]:
    await DataGrants(session, caller.actor()).revoke(
        GrantAuthority.of_app(caller.app, await get_person(session, operator_id)), acl_id
    )
    return {"ok": True}


@router.get("/data-permissions/holders")
async def data_holders(
    data_code: str,
    data_id: str,
    caller: CallerDep,
    session: SessionDep,
    min: GrantLevel = "READ",
) -> list[HolderOut]:
    return await DataPermissions(session).app_holders(
        caller.app, data_code=data_code, data_id=data_id, min_level=min
    )


class RostersOut(TypedDict):
    rosters: dict[str, dict[str, GrantLevel]]


@router.post("/data-permissions/rosters/batch")
async def data_rosters(body: AclBatch, caller: CallerDep, session: SessionDep) -> RostersOut:
    """多条数据各有哪些人 → {rosters: {data_id: {用户 id: 级别}}}。

    部门授权展开到人，对整类数据有权限的人也算在内，一个人有几处授权取最高的；停用的人不在里面。
    ★ 没登记过的数据不在结果里，和「登记过但没有人」（空的）分开。
    """
    return {
        "rosters": await DataPermissions(session).rosters(
            caller.app, data_code=body.data_code, data_ids=body.data_ids
        )
    }


@router.patch("/data-objects")
async def data_rename(body: DataRename, caller: CallerDep, session: SessionDep) -> dict[str, bool]:
    await DataGrants(session, caller.actor()).rename(
        caller.app, data_code=body.data_code, data_id=body.data_id, data_name=body.data_name
    )
    return {"ok": True}


_NO_PERMISSION: LevelOut = {"permission": "NONE", "sources": []}


@router.get("/data-permissions/check")
async def data_check(
    data_code: str,
    data_id: str,
    user_id: UUID,
    caller: ReadCallerDep,
    session: SessionDep,
) -> LevelOut:
    if caller.blocked:
        return _NO_PERMISSION
    return await DataPermissions(session).check(
        caller.app, data_code=data_code, data_id=data_id, user=await get_person(session, user_id)
    )


class LevelsOut(TypedDict):
    levels: dict[str, LevelName]


@router.post("/data-permissions/check/batch")
async def data_check_batch(
    body: CheckBatch,
    caller: ReadCallerDep,
    session: SessionDep,
) -> LevelsOut:
    """一个人对多条数据的有效级别 → {levels: {data_id: 级别}}。"""
    if caller.blocked:
        return {"levels": dict.fromkeys(body.data_ids, "NONE")}
    levels = await DataPermissions(session).check_batch(
        caller.app,
        data_code=body.data_code,
        data_ids=body.data_ids,
        user=await get_person(session, body.user_id),
    )
    return {"levels": levels}


@router.post("/data-permissions/type/batch")
async def data_type_level_batch(
    body: TypeBatch,
    caller: ReadCallerDep,
    session: SessionDep,
) -> LevelsOut:
    """一个人在多个编码上的整类级别 → {levels: {编码: 级别}}。还没登记的编码是 NONE。"""
    if caller.blocked:
        return {"levels": dict.fromkeys(body.data_codes, "NONE")}
    levels = await DataPermissions(session).type_levels(
        caller.app, data_codes=body.data_codes, user=await get_person(session, body.user_id)
    )
    return {"levels": levels}


class AccessibleBatchOut(TypedDict):
    users: dict[str, dict[str, AccessibleDataOut]]


@router.post("/data-permissions/accessible/batch")
async def data_accessible_batch(
    body: AccessibleBatch,
    caller: ReadCallerDep,
    session: SessionDep,
) -> AccessibleBatchOut:
    """多个人各自能访问哪些数据。

    → {users: {用户 id: {编码: {items: {data_id: 级别}, type_permission}}}}
    ★ items 只有授给单条数据的；整类授权看 type_permission（≥ min 就是全部都能访问），不展开。
    ★ 用户中心里没有的人不在结果里（没有任何权限）。
    """
    if caller.blocked:
        return {"users": {}}
    found = await DataPermissions(session).accessible_batch(
        caller.app,
        data_codes=body.data_codes,
        users=await People(session).by_ids(body.user_ids),
        min_level=body.min,
    )
    return {"users": {str(uid): by_code for uid, by_code in found.items()}}


@router.get("/data-permissions/type")
async def data_type_level(
    data_code: str,
    user_id: UUID,
    caller: ReadCallerDep,
    session: SessionDep,
) -> LevelOut:
    """用户对某编码下全部数据的级别（数据编码级授权）。"""
    if caller.blocked:
        return _NO_PERMISSION
    return await DataPermissions(session).type_level(
        caller.app, data_code=data_code, user=await get_person(session, user_id)
    )


@router.get("/data-permissions/accessible")
async def data_accessible(
    data_code: str,
    user_id: UUID,
    caller: ReadCallerDep,
    session: SessionDep,
    min: GrantLevel = "READ",
    scope: Literal["all", "data"] = "all",
    page: int = Query(1, ge=1),
    size: int = Query(100, ge=1, le=500),
) -> AccessiblePageOut:
    """scope=data：只看授给单条数据的（「我是成员的」），不含编码级授权。"""
    if caller.blocked:
        return {"items": [], "total": 0, "type_permission": "NONE"}
    return await DataPermissions(session).accessible(
        caller.app,
        data_code=data_code,
        user=await get_person(session, user_id),
        min_level=min,
        page=Page(page, size, max_size=500),
        include_type=scope == "all",
    )


@router.delete("/data-permissions")
async def data_delete(
    data_code: str, data_id: str, caller: CallerDep, session: SessionDep
) -> dict[str, int]:
    return await DataGrants(session, caller.actor()).remove(
        caller.app, data_code=data_code, data_ids=[data_id]
    )
