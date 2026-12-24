"""管理接口 · 密钥（含密钥上的调用方、版本、用量）。经 API 网关（/kms/v1/keys…）。

    GET    /v1/keys                                    列表（只列看得到的：这把密钥 ≥ 只读）
    POST   /v1/keys                                    建密钥并写上调用方（「全部密钥」读写）
    GET    /v1/keys/{id}                               详情：版本、调用方、近 24 小时
    PATCH  /v1/keys/{id}                               改用途说明（读写）
    POST   /v1/keys/{id}/rotate                        立即轮换（读写）
    POST   /v1/keys/{id}/disable · /enable             停用、恢复整把密钥（Owner）
    PUT    /v1/keys/{id}/callers                       改调用方（读写）：按差异逐条加、去
    POST   /v1/keys/{id}/versions/{n}/disable · /enable           停用、恢复版本（读写）
    POST   /v1/keys/{id}/versions/{n}/schedule-destroy            计划销毁（Owner，输入编码确认）
    POST   /v1/keys/{id}/versions/{n}/cancel-destroy              撤销销毁（Owner）
    GET    /v1/keys/{id}/usage                         近 N 天每天的次数

每次改动在同一个事务里记一条审计。
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any, TypedDict
from uuid import UUID

from atlas_base import utcnow
from fastapi import APIRouter, Query, Request
from pydantic import BaseModel, Field

from ..access import AdminLevel, AdminPrincipal, GrantService, Operation
from ..audit import AuditAction, AuditLog
from ..audit.log import DayUsage
from ..errors import Invalid, NotFound
from ..keys import Key
from .deps import AdminDep, KmsDep, SessionDep, admin_meta
from .views import KeyDetailOut, KeySummaryOut, key_detail, key_summary, ops_view

router = APIRouter(prefix="/v1/keys", tags=["keys"])

Callers = dict[str, list[Operation]]


class KeyCreate(BaseModel):
    code: str = Field(max_length=64)
    purpose: str = Field(default="", max_length=200)
    #: 调用方编码（X-Caller-App）→ 操作；至少一个
    callers: Callers


class KeyPatch(BaseModel):
    purpose: str = Field(max_length=200)


class CallersPut(BaseModel):
    callers: Callers


class DestroyIn(BaseModel):
    days: int = 30
    #: 输入密钥编码确认：不可恢复
    confirm: str


class StatusIn(BaseModel):
    #: 停用整把密钥也要输入编码确认
    confirm: str = ""


async def _load(kms: KmsDep, session: SessionDep, key_uuid: UUID) -> Key:
    key = await kms.keys(session).by_uuid(key_uuid)
    if key is None:
        raise NotFound("KEY_NOT_FOUND", "没有这把密钥")
    return key


async def _detail(kms: KmsDep, session: SessionDep, p: AdminPrincipal, key: Key) -> KeyDetailOut:
    audit = AuditLog(session)
    now = utcnow()
    since = now - timedelta(hours=24)
    callers = await GrantService(session).by_key(key.key_uuid)
    counts = await audit.counts([key.key_uuid], since)
    creators = await audit.creators([key.key_uuid])
    summary = key_summary(
        key,
        p=p,
        policy=kms.policy,
        callers=callers,
        last24h=counts[key.key_uuid],
        created_by=creators.get(key.key_uuid),
    )
    disabled_at = {
        v.version: v.state_changed_at
        for v in key.versions
        if v.state in ("disabled", "pending_destroy") and v.state_changed_at
    }
    return key_detail(
        key,
        summary=summary,
        usage=await audit.usage(
            key.key_uuid,
            since=since,
            disabled_at=disabled_at,
        ),
        rotation_days=kms.settings.rotation_days,
    )


class KeysOut(TypedDict):
    items: list[KeySummaryOut]
    callers: list[Any]
    rotation_days: int


@router.get("")
async def list_keys(p: AdminDep, kms: KmsDep, session: SessionDep) -> KeysOut:
    keys = [k for k in await kms.keys(session).all() if p.level(k.key_uuid) >= AdminLevel.READ]
    ids = [k.key_uuid for k in keys]
    audit = AuditLog(session)
    grants = await GrantService(session).by_keys(ids)
    counts = await audit.counts(ids, utcnow() - timedelta(hours=24))
    creators = await audit.creators(ids)
    items = [
        key_summary(
            k,
            p=p,
            policy=kms.policy,
            callers=grants.get(k.key_uuid, {}),
            last24h=counts[k.key_uuid],
            created_by=creators.get(k.key_uuid),
        )
        for k in keys
    ]
    return {
        "items": items,
        "callers": sorted({c for i in items for c in i["callers"]}),
        "rotation_days": kms.settings.rotation_days,
    }


@router.post("", status_code=201)
async def create_key(
    body: KeyCreate, request: Request, p: AdminDep, kms: KmsDep, session: SessionDep
) -> KeyDetailOut:
    p.require(AdminLevel.WRITE, what="建密钥")
    callers = {c: ops for c, ops in body.callers.items() if ops}
    if not callers:
        raise Invalid("NO_CALLERS", "至少写一个调用方：不在密钥上的调用方来加解密，一律 403")
    now = utcnow()
    key = await kms.lifecycle(session).create(body.code, body.purpose, p.uid, now)
    added, _ = await GrantService(session).replace(key.key_uuid, callers, p.uid)
    AuditLog(session).record(
        admin_meta(request, kms, p),
        AuditAction.KEY_CREATE,
        key_uuid=key.key_uuid,
        key_code=key.code,
        version=1,
        params={"purpose": key.purpose, "callers": {c: ops_view(o) for c, o in added.items()}},
        at=now,
    )
    # 在用户中心登记成数据对象，建的人是 Owner：之后才能按单把密钥授权。失败就整个不建
    await kms.uc.register_key(p.uid, p.tenant_uuid, key.key_uuid, key.code)
    kms.authz.forget(p.uid, p.tenant_uuid)
    return await _detail(kms, session, p, key)


@router.get("/{key_uuid}")
async def get_key(key_uuid: UUID, p: AdminDep, kms: KmsDep, session: SessionDep) -> KeyDetailOut:
    p.require(AdminLevel.READ, key_uuid, what="看这把密钥")
    return await _detail(kms, session, p, await _load(kms, session, key_uuid))


@router.patch("/{key_uuid}")
async def patch_key(
    key_uuid: UUID, body: KeyPatch, request: Request, p: AdminDep, kms: KmsDep, session: SessionDep
) -> KeyDetailOut:
    p.require(AdminLevel.WRITE, key_uuid, what="改用途说明")
    old = (await _load(kms, session, key_uuid)).purpose
    key = await kms.lifecycle(session).set_purpose(key_uuid, body.purpose)
    AuditLog(session).record(
        admin_meta(request, kms, p),
        AuditAction.KEY_UPDATE,
        key_uuid=key.key_uuid,
        key_code=key.code,
        params={"purpose": {"from": old, "to": key.purpose}},
    )
    return await _detail(kms, session, p, key)


@router.post("/{key_uuid}/rotate")
async def rotate_key(
    key_uuid: UUID, request: Request, p: AdminDep, kms: KmsDep, session: SessionDep
) -> KeyDetailOut:
    p.require(AdminLevel.WRITE, key_uuid, what="轮换")
    now = utcnow()
    key, old, new = await kms.lifecycle(session).rotate(key_uuid, now)
    AuditLog(session).record(
        admin_meta(request, kms, p),
        AuditAction.KEY_ROTATE,
        key_uuid=key.key_uuid,
        key_code=key.code,
        version=new.version,
        params={"by": "手动", "from": old, "to": new.version},
        at=now,
    )
    return await _detail(kms, session, p, key)


async def _set_status(
    key_uuid: UUID,
    enabled: bool,
    body: StatusIn,
    request: Request,
    p: AdminPrincipal,
    kms: KmsDep,
    session: SessionDep,
) -> KeyDetailOut:
    p.require(AdminLevel.OWNER, key_uuid, what="停用、恢复整把密钥")
    current = await _load(kms, session, key_uuid)
    if not enabled and body.confirm.strip() != current.code:
        raise Invalid("CONFIRM_MISMATCH", "输入的编码和这把密钥对不上")
    key = await kms.lifecycle(session).set_key_status(key_uuid, enabled)
    AuditLog(session).record(
        admin_meta(request, kms, p),
        AuditAction.KEY_STATUS,
        key_uuid=key.key_uuid,
        key_code=key.code,
        params={"status": key.status},
    )
    return await _detail(kms, session, p, key)


@router.post("/{key_uuid}/disable")
async def disable_key(
    key_uuid: UUID, body: StatusIn, request: Request, p: AdminDep, kms: KmsDep, session: SessionDep
) -> KeyDetailOut:
    return await _set_status(key_uuid, False, body, request, p, kms, session)


@router.post("/{key_uuid}/enable")
async def enable_key(
    key_uuid: UUID, request: Request, p: AdminDep, kms: KmsDep, session: SessionDep
) -> KeyDetailOut:
    return await _set_status(key_uuid, True, StatusIn(), request, p, kms, session)


@router.put("/{key_uuid}/callers")
async def put_callers(
    key_uuid: UUID,
    body: CallersPut,
    request: Request,
    p: AdminDep,
    kms: KmsDep,
    session: SessionDep,
) -> KeyDetailOut:
    p.require(AdminLevel.WRITE, key_uuid, what="改调用方")
    key = await _load(kms, session, key_uuid)
    added, removed = await GrantService(session).replace(key.key_uuid, body.callers, p.uid)
    audit = AuditLog(session)
    meta = admin_meta(request, kms, p)
    for caller, ops in removed.items():
        audit.record(
            meta,
            AuditAction.REVOKE,
            key_uuid=key.key_uuid,
            key_code=key.code,
            params={"caller": caller, "ops": ops_view(ops)},
        )
    for caller, ops in added.items():
        audit.record(
            meta,
            AuditAction.GRANT,
            key_uuid=key.key_uuid,
            key_code=key.code,
            params={"caller": caller, "ops": ops_view(ops)},
        )
    return await _detail(kms, session, p, key)


async def _version_op(
    key_uuid: UUID,
    n: int,
    action: AuditAction,
    need: AdminLevel,
    request: Request,
    p: AdminPrincipal,
    kms: KmsDep,
    session: SessionDep,
    *,
    days: int | None = None,
) -> KeyDetailOut:
    p.require(need, key_uuid, what="这个版本操作")
    now = utcnow()
    life = kms.lifecycle(session)
    if action is AuditAction.VERSION_DISABLE:
        key, v = await life.disable(key_uuid, n, p.uid, now)
    elif action is AuditAction.VERSION_ENABLE:
        key, v = await life.enable(key_uuid, n, p.uid, now)
    elif action is AuditAction.SCHEDULE_DESTROY:
        assert days is not None
        key, v = await life.schedule_destroy(key_uuid, n, days, p.uid, now)
    else:
        key, v = await life.cancel_destroy(key_uuid, n, p.uid, now)
    params: dict[str, Any] = {}
    if v.destroy_after:
        params = {"days": days, "destroy_after": v.destroy_after.isoformat()}
    AuditLog(session).record(
        admin_meta(request, kms, p),
        action,
        key_uuid=key.key_uuid,
        key_code=key.code,
        version=n,
        params=params,
        at=now,
    )
    return await _detail(kms, session, p, key)


@router.post("/{key_uuid}/versions/{n}/disable")
async def disable_version(
    key_uuid: UUID, n: int, request: Request, p: AdminDep, kms: KmsDep, session: SessionDep
) -> KeyDetailOut:
    return await _version_op(
        key_uuid, n, AuditAction.VERSION_DISABLE, AdminLevel.WRITE, request, p, kms, session
    )


@router.post("/{key_uuid}/versions/{n}/enable")
async def enable_version(
    key_uuid: UUID, n: int, request: Request, p: AdminDep, kms: KmsDep, session: SessionDep
) -> KeyDetailOut:
    return await _version_op(
        key_uuid, n, AuditAction.VERSION_ENABLE, AdminLevel.WRITE, request, p, kms, session
    )


@router.post("/{key_uuid}/versions/{n}/schedule-destroy")
async def schedule_destroy(
    key_uuid: UUID,
    n: int,
    body: DestroyIn,
    request: Request,
    p: AdminDep,
    kms: KmsDep,
    session: SessionDep,
) -> KeyDetailOut:
    p.require(AdminLevel.OWNER, key_uuid, what="计划销毁")
    key = await _load(kms, session, key_uuid)
    if body.confirm.strip() != key.code:
        raise Invalid("CONFIRM_MISMATCH", "输入的编码和这把密钥对不上")
    return await _version_op(
        key_uuid,
        n,
        AuditAction.SCHEDULE_DESTROY,
        AdminLevel.OWNER,
        request,
        p,
        kms,
        session,
        days=body.days,
    )


@router.post("/{key_uuid}/versions/{n}/cancel-destroy")
async def cancel_destroy(
    key_uuid: UUID, n: int, request: Request, p: AdminDep, kms: KmsDep, session: SessionDep
) -> KeyDetailOut:
    return await _version_op(
        key_uuid, n, AuditAction.CANCEL_DESTROY, AdminLevel.OWNER, request, p, kms, session
    )


class UsageOut(TypedDict):
    key_id: str
    days: list[DayUsage]


@router.get("/{key_uuid}/usage")
async def usage(
    key_uuid: UUID,
    p: AdminDep,
    kms: KmsDep,
    session: SessionDep,
    days: int = Query(14, ge=1, le=90),
) -> UsageOut:
    p.require(AdminLevel.READ, key_uuid, what="看用量")
    key = await _load(kms, session, key_uuid)
    audit = AuditLog(session)
    now = utcnow()
    return {"key_id": str(key.key_uuid), "days": await audit.daily(key.key_uuid, days, now)}
