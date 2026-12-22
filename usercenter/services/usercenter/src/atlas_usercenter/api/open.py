"""开放接口 /open/v1（应用接入设计 §14、权限设计 §16、内网身份传递 §11）。

★ 内网调用免令牌：调用方应用 = 请求头 X-Caller-App（应用编码），租户 = X-Tenant-Id
  （缺省按 X-Uid 推，见 deps._open_tenant）。网关不转发 /open/*。
★ 每个请求都限定在调用方应用：只能看到本应用的角色 / 菜单 / 数据编码、本应用可访问范围内的用户。
★ 也限定在租户（租户设计 §09）：别的租户的用户 / 部门 / 数据一律 404。
★ 租户停用、到期：只读的权限查询（授权快照、操作码判定、数据权限的 check / type / accessible）
  照常回答「无权限」，其余接口 403 TENANT_DISABLED。业务系统不知道租户状态、只认权限。
★ /auth/token（App Key / Secret 换令牌）留给以后经网关接入的外部应用；内网应用不用它，
  本文件的接口也不认令牌。代为校验密码（verify-password）随各应用自己的登录一起下线。
★ 批量接口（/batch 结尾，一次最多 BATCH_MAX 个）：业务系统要问「一页数据 / 一批人」时用它们，
  不许循环调单条接口，并发发出多个单条请求也不行。单条接口是批量的特例，判权规则只有一份。
      POST /users/batch                        一批人的名字、账号、状态
      POST /data-permissions/check/batch       一个人对多条数据的级别
      POST /data-permissions/type/batch        一个人在多个编码上的整类级别
      POST /data-permissions/accessible/batch  多个人各自能访问哪些数据（可以一次问几个编码）
      POST /data-permissions/acl/batch         多条数据各自的授权
      POST /data-permissions/objects/batch     给多条数据写授权（登记也用它）
      POST /data-permissions/objects/delete    清掉多条数据
      POST /data-permissions/acl/revoke        收回多条授权
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Query, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select

from ..app.service import AppService
from ..audit import Actor
from ..common import Page, iso
from ..db.models import App, Dept, Tenant, TenantApp, User
from ..db.tenancy import platform_scope
from ..errors import Invalid, NotFound
from ..org.service import OrgService
from ..perm.data import DataService, ObjectGrants, Subject
from ..perm.effective import authz_snapshot
from ..perm.service import GrantService  # noqa: F401  (保持模块加载顺序，避免循环导入)
from ..states import Status
from ..user.digital import DigitalEmployeeService, digital_view
from .deps import (
    OpenActorDep,
    OpenAppDep,
    OpenReadActorDep,
    OpenReadAppDep,
    SessionDep,
    SettingsDep,
    tenant_blocked,
)

router = APIRouter(prefix="/open/v1", tags=["open"])

#: 批量接口一次最多多少个：再多的由调用方分批
BATCH_MAX = 500

type Uuids = Annotated[list[UUID], Field(max_length=BATCH_MAX)]
type DataIds = Annotated[list[str], Field(max_length=BATCH_MAX)]
type DataCodes = Annotated[list[str], Field(max_length=50)]
type Level = Literal["READ", "WRITE", "OWNER"]


class TokenBody(BaseModel):
    app_key: str
    app_secret: str
    #: 企业代码：令牌绑定到这个租户。只有一个租户时可省
    tenant_code: str | None = None


class GrantItem(BaseModel):
    permission: Literal["READ", "WRITE", "OWNER"]
    subject_type: Literal["USER", "DEPT"]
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
    min: Level = "READ"


class AclBatch(BaseModel):
    data_code: str
    data_ids: DataIds


class AclPatch(BaseModel):
    operator_id: UUID
    permission: Literal["READ", "WRITE", "OWNER"] | None = None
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
    permission: Literal["READ", "WRITE", "OWNER"]
    subject_type: Literal["USER", "DEPT"]
    subject_id: UUID | None = None
    subject_account: str | None = None
    include_sub: bool = False
    operator_id: UUID | None = None


async def _user(session: SessionDep, user_id: UUID) -> User:
    u = (await session.execute(select(User).where(User.uuid == user_id))).scalar_one_or_none()
    if u is None:
        raise NotFound("USER_NOT_FOUND", "用户不存在")
    return u


async def _users(session: SessionDep, user_ids: Sequence[UUID]) -> list[User]:
    if not user_ids:
        return []
    rows = await session.scalars(
        select(User).where(User.uuid.in_(set(user_ids))).order_by(User.account)
    )
    return list(rows)


def _user_brief(u: User) -> dict[str, Any]:
    return {
        "id": str(u.uuid),
        "user_type": u.user_type,
        "account": u.account,
        "name": u.name,
        "email": u.email,
        "status": u.status,
        "dept_id": str(u.dept_uuid) if u.dept_uuid else None,
        "owner_id": str(u.owner_uuid) if u.owner_uuid else None,
    }


async def _user_info(session: SessionDep, u: User) -> dict[str, Any]:
    org = OrgService(session, Actor.system())
    dept = await org.get(u.dept_uuid) if u.dept_uuid else None
    manager, source = await org.manager_of(u)
    source_app = (
        await session.scalar(select(App.code).where(App.uuid == u.source_app_uuid))
        if u.source_app_uuid
        else None
    )
    return {
        "id": str(u.uuid),
        "tenant_id": str(u.tenant_uuid),
        "user_type": u.user_type,
        "account": u.account,
        "name": u.name,
        "email": u.email,
        "status": u.status,
        # 数字员工不进组织树：没有部门、没有直属上级
        "dept": {
            "id": str(dept.uuid),
            "path": " / ".join((await org.path_names(dept))[1:]) or dept.name,
        }
        if dept
        else None,
        "owner_id": str(u.owner_uuid) if u.owner_uuid else None,
        "source_app": source_app,
        "external_ref": u.external_ref,
        "manager": {
            "id": str(manager.uuid),
            "name": manager.name,
            "account": manager.account,
            "source": source,
        }
        if manager
        else None,
    }


@router.post("/auth/token")
async def token(body: TokenBody, session: SessionDep, settings: SettingsDep) -> dict[str, Any]:
    with platform_scope(session):
        tok, ttl, tenant = await AppService(session, Actor.system(), settings).issue_token(
            body.app_key, body.app_secret, body.tenant_code
        )
    return {
        "access_token": tok,
        "token_type": "Bearer",
        "expires_in": ttl,
        "tenant": {"id": str(tenant.uuid), "code": tenant.code, "name": tenant.name},
    }


@router.get("/tenants")
async def tenants(app: OpenAppDep, session: SessionDep) -> list[dict[str, Any]]:
    """开通了本应用的租户 —— 多租户应用据此为每个租户换令牌（租户设计 §09）。
    is_system 标出系统租户。

    ★ 只返回开通了**本应用**的；租户内的任何数据都不在这里。
    """
    with platform_scope(session):
        rows = (
            await session.execute(
                select(Tenant)
                .join(TenantApp, TenantApp.tenant_uuid == Tenant.uuid)
                .where(TenantApp.app_uuid == app.uuid, TenantApp.status == Status.ACTIVE)
                .order_by(Tenant.id)
            )
        ).scalars()
        return [
            {
                "id": str(t.uuid),
                "code": t.code,
                "name": t.name,
                "status": t.status,
                # 系统租户（运营团队所在的）：业务系统据此判「运营管理员」这类
                # 只在系统租户里成立的权限
                "is_system": t.is_system,
            }
            for t in rows
        ]


@router.get("/users/by-account/{account}")
async def user_by_account(account: str, app: OpenAppDep, session: SessionDep) -> dict[str, Any]:
    u = (
        await session.execute(select(User).where(User.account == account.lower()))
    ).scalar_one_or_none()
    if u is None:
        raise NotFound("USER_NOT_FOUND", "用户不存在")
    return await _user_info(session, u)


@router.post("/users/batch")
async def users_batch(
    body: UsersBatch, app: OpenAppDep, session: SessionDep
) -> list[dict[str, Any]]:
    """按 id 取一批人（含已停用的、数字员工）：显示名字用。查不到的不在结果里。

    只有基本资料；要部门路径、直属上级的用 GET /users/{id}。
    """
    return [_user_brief(u) for u in await _users(session, body.ids)]


@router.get("/users/{user_id}")
async def user_by_id(user_id: UUID, app: OpenAppDep, session: SessionDep) -> dict[str, Any]:
    return await _user_info(session, await _user(session, user_id))


@router.get("/users")
async def list_users(
    app: OpenAppDep,
    session: SessionDep,
    q: str | None = None,
    dept_id: UUID | None = None,
    include_sub: bool = True,
    types: str = "human",
    page: int = Query(1, ge=1),
    size: int = Query(50, ge=1, le=200),
) -> dict[str, Any]:
    """选人：返回本租户的未停用用户（开通了应用就全员可用）。

    types：human（缺省）、digital，逗号分隔 —— 缺省只有人，已接入应用的选人器行为不变，
    想选数字员工的应用显式开启。按部门查询（dept_id）永远不返回数字员工。
    email、owner_id：代码仓库按邮箱给实例账号找候选成员、显示数字员工的所有者，一次取齐不逐个查。
    """
    pg = Page(page, size)
    wanted = {t.strip() for t in types.split(",") if t.strip()}
    if not wanted <= {"human", "digital"}:
        raise Invalid("VALIDATION_FAILED", "types 只能是 human、digital")
    stmt = (
        select(User)
        .outerjoin(Dept, Dept.uuid == User.dept_uuid)
        .where(User.status == Status.ACTIVE, User.user_type.in_(wanted))
    )
    if dept_id:
        d = await OrgService(session, Actor.system()).get(dept_id)
        stmt = (
            stmt.where(Dept.path.like(d.path + "%"))
            if include_sub
            else stmt.where(User.dept_uuid == d.uuid)
        )
    if q:
        like = f"%{q.strip().lower()}%"
        stmt = stmt.where(or_(func.lower(User.name).like(like), User.account.like(like)))
    total = await session.scalar(select(func.count()).select_from(stmt.subquery()))
    users = list(
        await session.scalars(stmt.order_by(User.account).offset(pg.offset).limit(pg.limit))
    )
    return {
        "total": total,
        "items": [_user_brief(u) for u in users],
    }


# ───────────────────────────── 数字员工（数字员工设计 §4）


class DigitalCreate(BaseModel):
    external_ref: str
    name: str
    owner_id: UUID
    description: str | None = None


class DigitalPatch(BaseModel):
    name: str | None = None
    description: str | None = None
    owner_id: UUID | None = None


async def _digital_out(session: SessionDep, u: User) -> dict[str, Any]:
    app = await session.scalar(select(App).where(App.uuid == u.source_app_uuid))
    return digital_view(u, app)


@router.post("/digital-employees")
async def digital_create(
    body: DigitalCreate,
    app: OpenAppDep,
    actor: OpenActorDep,
    session: SessionDep,
    response: Response,
) -> dict[str, Any]:
    """幂等：(调用应用, external_ref) 已有就返回已有的（200），否则新建（201）。"""
    user, created = await DigitalEmployeeService(session, actor).create(
        app,
        external_ref=body.external_ref,
        name=body.name,
        owner_uuid=body.owner_id,
        description=body.description,
    )
    response.status_code = 201 if created else 200
    return await _digital_out(session, user)


@router.get("/digital-employees")
async def digital_find(
    external_ref: str, app: OpenAppDep, actor: OpenActorDep, session: SessionDep
) -> dict[str, Any]:
    """按外部引用查本应用建的数字员工（不确定是否已建成时先查，用于补偿）。"""
    user = await DigitalEmployeeService(session, actor).find(app, external_ref)
    if user is None:
        raise NotFound("DIGITAL_EMPLOYEE_NOT_FOUND", "数字员工不存在")
    return await _digital_out(session, user)


@router.get("/digital-employees/{user_id}")
async def digital_get(
    user_id: UUID, app: OpenAppDep, actor: OpenActorDep, session: SessionDep
) -> dict[str, Any]:
    return await _digital_out(session, await DigitalEmployeeService(session, actor).get(user_id))


@router.patch("/digital-employees/{user_id}")
async def digital_patch(
    user_id: UUID, body: DigitalPatch, app: OpenAppDep, actor: OpenActorDep, session: SessionDep
) -> dict[str, Any]:
    user = await DigitalEmployeeService(session, actor).update(
        app, user_id, name=body.name, description=body.description, owner_uuid=body.owner_id
    )
    return await _digital_out(session, user)


@router.post("/digital-employees/{user_id}/disable")
async def digital_disable(
    user_id: UUID, app: OpenAppDep, actor: OpenActorDep, session: SessionDep
) -> dict[str, Any]:
    user = await DigitalEmployeeService(session, actor).set_status(app, user_id, "disabled")
    return await _digital_out(session, user)


@router.post("/digital-employees/{user_id}/enable")
async def digital_enable(
    user_id: UUID, app: OpenAppDep, actor: OpenActorDep, session: SessionDep
) -> dict[str, Any]:
    user = await DigitalEmployeeService(session, actor).set_status(app, user_id, "active")
    return await _digital_out(session, user)


@router.get("/depts/tree")
async def depts(app: OpenAppDep, session: SessionDep) -> list[dict[str, Any]]:
    rows = await session.scalars(select(Dept).order_by(Dept.depth, Dept.sort, Dept.name))
    return [
        {
            "id": str(d.uuid),
            "parent_id": str(d.parent_uuid) if d.parent_uuid else None,
            "name": d.name,
            "leader_id": str(d.leader_uuid) if d.leader_uuid else None,
        }
        for d in rows
    ]


@router.get("/users/{user_id}/authz")
async def authz(user_id: UUID, app: OpenReadAppDep, session: SessionDep) -> dict[str, Any]:
    """★ 租户停用、到期时照常回答：can_access=false，角色、操作码、菜单都为空（无权限）。"""
    u = await _user(session, user_id)
    snap = await authz_snapshot(session, u, app)
    from ..db.types import utcnow

    return {
        # tenant_id：各应用以它为准建立租户上下文，并核对请求头里的 X-Tenant-Id
        "user": {
            "id": str(u.uuid),
            "account": u.account,
            "name": u.name,
            "status": u.status,
            "tenant_id": str(u.tenant_uuid),
        },
        **snap,
        "computed_at": iso(utcnow()),
    }


@router.post("/authz/check")
async def check(body: CheckBody, app: OpenReadAppDep, session: SessionDep) -> dict[str, Any]:
    u = await _user(session, body.user_id)
    snap = await authz_snapshot(session, u, app)
    return {"allowed": body.permission in snap["permissions"], "roles": snap["roles"]}


async def _grants(
    session: SessionDep, items: Sequence[DataWrite | GrantItem]
) -> list[tuple[Any, Subject, bool]]:
    """请求里的授权 → (级别, 对象, 含下级)。按账号给的用户一次查出 id。"""
    accounts = {
        g.subject_account.lower()
        for g in items
        if g.subject_type == "USER" and g.subject_id is None and g.subject_account
    }
    ids: dict[str, UUID] = {}
    if accounts:
        rows = await session.execute(
            select(User.account, User.uuid).where(User.account.in_(accounts))
        )
        ids = dict(rows.tuples().all())
    out: list[tuple[Any, Subject, bool]] = []
    for g in items:
        subject_id = g.subject_id
        if g.subject_type == "DEPT":
            if subject_id is None:
                raise Invalid("VALIDATION_FAILED", "DEPT 授权须给 subject_id")
            out.append((g.permission, ("dept", subject_id), g.include_sub))
            continue
        if subject_id is None:
            if not g.subject_account:
                raise Invalid("VALIDATION_FAILED", "USER 授权须给 subject_id 或 subject_account")
            subject_id = ids.get(g.subject_account.lower())
            if subject_id is None:
                raise Invalid("SUBJECT_NOT_FOUND", "用户不存在")
        out.append((g.permission, ("user", subject_id), g.include_sub))
    return out


@router.post("/data-permissions", status_code=201)
async def data_write(
    body: DataWrite, app: OpenAppDep, actor: OpenActorDep, session: SessionDep
) -> dict[str, Any]:
    operator = await _user(session, body.operator_id) if body.operator_id else None
    return await DataService(session, actor).open_write_batch(
        app,
        data_code=body.data_code,
        data_id=body.data_id,
        data_name=body.data_name,
        grants=await _grants(session, [body]),
        operator=operator,
    )


@router.post("/data-permissions/batch", status_code=201)
async def data_write_batch(
    body: DataBatchWrite, app: OpenAppDep, actor: OpenActorDep, session: SessionDep
) -> dict[str, Any]:
    """给一条数据一次写入多条授权（如新建团队时写入多名管理员与初始成员）。"""
    operator = await _user(session, body.operator_id) if body.operator_id else None
    return await DataService(session, actor).open_write_batch(
        app,
        data_code=body.data_code,
        data_id=body.data_id,
        data_name=body.data_name,
        grants=await _grants(session, body.grants),
        operator=operator,
    )


@router.post("/data-permissions/objects/batch", status_code=201)
async def data_write_objects(
    body: ObjectsWrite, app: OpenAppDep, actor: OpenActorDep, session: SessionDep
) -> dict[str, Any]:
    """给多条数据写授权，在一个事务里：有一条不合规就都不写。规则同 /batch。"""
    operator = await _user(session, body.operator_id) if body.operator_id else None
    parsed = iter(await _grants(session, [g for o in body.objects for g in o.grants]))
    return await DataService(session, actor).open_write_objects(
        app,
        data_code=body.data_code,
        objects=[
            ObjectGrants(o.data_id, o.data_name, [next(parsed) for _ in o.grants])
            for o in body.objects
        ],
        operator=operator,
    )


@router.post("/data-permissions/objects/delete")
async def data_delete_objects(
    body: ObjectsDelete, app: OpenAppDep, actor: OpenActorDep, session: SessionDep
) -> dict[str, int]:
    """清掉多条数据和它们的全部授权（没登记过的跳过）。"""
    return await DataService(session, actor).open_delete_batch(
        app, data_code=body.data_code, data_ids=body.data_ids
    )


@router.post("/data-permissions/acl/batch")
async def data_acl_batch(
    body: AclBatch, app: OpenAppDep, actor: OpenActorDep, session: SessionDep
) -> dict[str, dict[str, list[dict[str, Any]]]]:
    """多条数据各自的授权 → {items: {data_id: [授权]}}；还没登记的是空列表。"""
    items = await DataService(session, actor).open_acl_batch(
        app, data_code=body.data_code, data_ids=body.data_ids
    )
    return {"items": items}


@router.post("/data-permissions/acl/revoke")
async def data_acl_revoke(
    body: AclRevoke, app: OpenAppDep, actor: OpenActorDep, session: SessionDep
) -> dict[str, int]:
    """收回多条授权（可以落在不同的数据上）。已经不在的跳过；有一条不能收就都不收。"""
    return await DataService(session, actor).open_revoke_batch(
        app, body.acl_ids, await _user(session, body.operator_id)
    )


@router.get("/data-permissions/acl")
async def data_acl(
    data_code: str, data_id: str, app: OpenAppDep, actor: OpenActorDep, session: SessionDep
) -> list[dict[str, Any]]:
    return await DataService(session, actor).open_acl(app, data_code=data_code, data_id=data_id)


@router.patch("/data-permissions/acl/{acl_id}")
async def data_acl_patch(
    acl_id: UUID, body: AclPatch, app: OpenAppDep, actor: OpenActorDep, session: SessionDep
) -> dict[str, bool]:
    await DataService(session, actor).open_update_acl(
        app,
        acl_id,
        await _user(session, body.operator_id),
        level=body.permission,
        include_sub=body.include_sub,
    )
    return {"ok": True}


@router.delete("/data-permissions/acl/{acl_id}")
async def data_acl_delete(
    acl_id: UUID, operator_id: UUID, app: OpenAppDep, actor: OpenActorDep, session: SessionDep
) -> dict[str, bool]:
    await DataService(session, actor).open_delete_acl(
        app, acl_id, await _user(session, operator_id)
    )
    return {"ok": True}


@router.get("/data-permissions/holders")
async def data_holders(
    data_code: str,
    data_id: str,
    app: OpenAppDep,
    actor: OpenActorDep,
    session: SessionDep,
    min: str = "READ",
) -> list[dict[str, Any]]:
    return await DataService(session, actor).open_holders(
        app, data_code=data_code, data_id=data_id, min_level=min
    )


@router.patch("/data-objects")
async def data_rename(
    body: DataRename, app: OpenAppDep, actor: OpenActorDep, session: SessionDep
) -> dict[str, bool]:
    await DataService(session, actor).open_rename(
        app, data_code=body.data_code, data_id=body.data_id, data_name=body.data_name
    )
    return {"ok": True}


#: 租户停用、到期时数据权限的查询结果：无权限（业务系统按普通的无权限处理）
_NO_PERMISSION: dict[str, Any] = {"permission": "NONE", "sources": []}


@router.get("/data-permissions/check")
async def data_check(
    request: Request,
    data_code: str,
    data_id: str,
    user_id: UUID,
    app: OpenReadAppDep,
    actor: OpenReadActorDep,
    session: SessionDep,
) -> dict[str, Any]:
    if tenant_blocked(request):
        return _NO_PERMISSION
    return await DataService(session, actor).open_check(
        app, data_code=data_code, data_id=data_id, user=await _user(session, user_id)
    )


@router.post("/data-permissions/check/batch")
async def data_check_batch(
    request: Request,
    body: CheckBatch,
    app: OpenReadAppDep,
    actor: OpenReadActorDep,
    session: SessionDep,
) -> dict[str, dict[str, str]]:
    """一个人对多条数据的有效级别 → {levels: {data_id: 级别}}。"""
    if tenant_blocked(request):
        return {"levels": dict.fromkeys(body.data_ids, "NONE")}
    levels = await DataService(session, actor).open_check_batch(
        app,
        data_code=body.data_code,
        data_ids=body.data_ids,
        user=await _user(session, body.user_id),
    )
    return {"levels": levels}


@router.post("/data-permissions/type/batch")
async def data_type_level_batch(
    request: Request,
    body: TypeBatch,
    app: OpenReadAppDep,
    actor: OpenReadActorDep,
    session: SessionDep,
) -> dict[str, dict[str, str]]:
    """一个人在多个编码上的整类级别 → {levels: {编码: 级别}}。还没登记的编码是 NONE。"""
    if tenant_blocked(request):
        return {"levels": dict.fromkeys(body.data_codes, "NONE")}
    levels = await DataService(session, actor).open_type_levels(
        app, data_codes=body.data_codes, user=await _user(session, body.user_id)
    )
    return {"levels": levels}


@router.post("/data-permissions/accessible/batch")
async def data_accessible_batch(
    request: Request,
    body: AccessibleBatch,
    app: OpenReadAppDep,
    actor: OpenReadActorDep,
    session: SessionDep,
) -> dict[str, dict[str, dict[str, Any]]]:
    """多个人各自能访问哪些数据。

    → {users: {用户 id: {编码: {items: {data_id: 级别}, type_permission}}}}
    ★ items 只有授给单条数据的；整类授权看 type_permission（≥ min 就是全部都能访问），不展开。
    ★ 用户中心里没有的人不在结果里（没有任何权限）。
    """
    if tenant_blocked(request):
        return {"users": {}}
    found = await DataService(session, actor).open_accessible_batch(
        app,
        data_codes=body.data_codes,
        users=await _users(session, body.user_ids),
        min_level=body.min,
    )
    return {"users": {str(uid): by_code for uid, by_code in found.items()}}


@router.get("/data-permissions/type")
async def data_type_level(
    request: Request,
    data_code: str,
    user_id: UUID,
    app: OpenReadAppDep,
    actor: OpenReadActorDep,
    session: SessionDep,
) -> dict[str, Any]:
    """用户对某编码下全部数据的级别（数据编码级授权）。"""
    if tenant_blocked(request):
        return _NO_PERMISSION
    return await DataService(session, actor).open_type_level(
        app, data_code=data_code, user=await _user(session, user_id)
    )


@router.get("/data-permissions/accessible")
async def data_accessible(
    request: Request,
    data_code: str,
    user_id: UUID,
    app: OpenReadAppDep,
    actor: OpenReadActorDep,
    session: SessionDep,
    min: str = "READ",
    scope: Literal["all", "data"] = "all",
    page: int = Query(1, ge=1),
    size: int = Query(100, ge=1, le=500),
) -> dict[str, Any]:
    """scope=data：只看授给单条数据的（「我是成员的」），不含编码级授权。"""
    if tenant_blocked(request):
        return {"items": [], "total": 0, "type_permission": "NONE"}
    return await DataService(session, actor).open_accessible(
        app,
        data_code=data_code,
        user=await _user(session, user_id),
        min_level=min,
        page=Page(page, size, max_size=500),
        include_type=scope == "all",
    )


@router.delete("/data-permissions")
async def data_delete(
    data_code: str, data_id: str, app: OpenAppDep, actor: OpenActorDep, session: SessionDep
) -> dict[str, int]:
    return await DataService(session, actor).open_delete(app, data_code=data_code, data_id=data_id)
