from __future__ import annotations

from datetime import timedelta
from typing import Any, TypedDict
from uuid import UUID

from atlas_base import utcnow
from atlas_opsapi import OperatorStamp
from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from ..access import GrantService, Operation
from ..audit import AuditAction, AuditLog
from ..errors import Invalid, NotFound
from ..i18n import t
from ..keys import Key
from .deps import KmsDep, Operator, SessionDep, operator, operator_meta
from .views import KeyDetailOut, KeySummaryOut, key_detail, key_summary

router = APIRouter(prefix="/keys", tags=["keys"], dependencies=[Depends(operator)])

Callers = dict[str, list[Operation]]


class KeyCreate(BaseModel):
    code: str = Field(max_length=64)
    purpose: str = Field(default="", max_length=200)
    callers: Callers


class KeyPatch(BaseModel):
    purpose: str = Field(max_length=200)


class CallersPut(BaseModel):
    callers: Callers


class DestroyIn(BaseModel):
    days: int = 30
    confirm: str


class StatusIn(BaseModel):
    confirm: str = ""


async def _load(kms: KmsDep, session: SessionDep, key_uuid: UUID) -> Key:
    key = await kms.keys(session).by_uuid(key_uuid)
    if key is None:
        raise NotFound("KEY_NOT_FOUND", t("key.notFound"))
    return key


async def _detail(kms: KmsDep, session: SessionDep, key: Key) -> KeyDetailOut:
    audit = AuditLog(session)
    now = utcnow()
    since = now - timedelta(hours=24)
    callers = await GrantService(session).by_key(key.key_uuid)
    counts = await audit.counts([key.key_uuid], since)
    creators = await audit.creators([key.key_uuid])
    summary = key_summary(
        key,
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
        destroy_days=(kms.settings.destroy_min_days, kms.settings.destroy_max_days),
    )


class KeysOut(TypedDict):
    items: list[KeySummaryOut]
    callers: list[str]
    rotation_days: int


@router.get("")
async def list_keys(kms: KmsDep, session: SessionDep) -> KeysOut:
    keys = await kms.keys(session).all()
    ids = [k.key_uuid for k in keys]
    audit = AuditLog(session)
    grants = await GrantService(session).by_keys(ids)
    counts = await audit.counts(ids, utcnow() - timedelta(hours=24))
    creators = await audit.creators(ids)
    items = [
        key_summary(
            k,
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
    body: KeyCreate, op: Operator, kms: KmsDep, session: SessionDep
) -> KeyDetailOut:
    callers = {c: ops for c, ops in body.callers.items() if ops}
    if not callers:
        raise Invalid("NO_CALLERS", t("key.noCallers"))
    now = utcnow()
    key = await kms.lifecycle(session).create(body.code, body.purpose, op.operator_uuid, now)
    added, _ = await GrantService(session).replace(key.key_uuid, callers, op.operator_uuid)
    AuditLog(session).record(
        operator_meta(kms, op),
        AuditAction.KEY_CREATE,
        key_uuid=key.key_uuid,
        key_code=key.code,
        version=1,
        params={"purpose": key.purpose, "callers": added},
        at=now,
    )
    return await _detail(kms, session, key)


@router.get("/{key_uuid}")
async def get_key(key_uuid: UUID, kms: KmsDep, session: SessionDep) -> KeyDetailOut:
    return await _detail(kms, session, await _load(kms, session, key_uuid))


@router.patch("/{key_uuid}")
async def patch_key(
    key_uuid: UUID, body: KeyPatch, op: Operator, kms: KmsDep, session: SessionDep
) -> KeyDetailOut:
    old = (await _load(kms, session, key_uuid)).purpose
    key = await kms.lifecycle(session).set_purpose(key_uuid, body.purpose)
    AuditLog(session).record(
        operator_meta(kms, op),
        AuditAction.KEY_UPDATE,
        key_uuid=key.key_uuid,
        key_code=key.code,
        params={"purpose": {"from": old, "to": key.purpose}},
    )
    return await _detail(kms, session, key)


@router.post("/{key_uuid}/rotate")
async def rotate_key(
    key_uuid: UUID, op: Operator, kms: KmsDep, session: SessionDep
) -> KeyDetailOut:
    now = utcnow()
    key, old, new = await kms.lifecycle(session).rotate(key_uuid, now)
    AuditLog(session).record(
        operator_meta(kms, op),
        AuditAction.KEY_ROTATE,
        key_uuid=key.key_uuid,
        key_code=key.code,
        version=new.version,
        params={"by": "手动", "from": old, "to": new.version},
        at=now,
    )
    return await _detail(kms, session, key)


async def _set_status(
    key_uuid: UUID,
    enabled: bool,
    body: StatusIn,
    op: OperatorStamp,
    kms: KmsDep,
    session: SessionDep,
) -> KeyDetailOut:
    current = await _load(kms, session, key_uuid)
    if not enabled and body.confirm.strip() != current.code:
        raise Invalid("CONFIRM_MISMATCH", t("key.confirmMismatch"))
    key = await kms.lifecycle(session).set_key_status(key_uuid, enabled)
    AuditLog(session).record(
        operator_meta(kms, op),
        AuditAction.KEY_STATUS,
        key_uuid=key.key_uuid,
        key_code=key.code,
        params={"status": key.status},
    )
    return await _detail(kms, session, key)


@router.post("/{key_uuid}/disable")
async def disable_key(
    key_uuid: UUID, body: StatusIn, op: Operator, kms: KmsDep, session: SessionDep
) -> KeyDetailOut:
    return await _set_status(key_uuid, False, body, op, kms, session)


@router.post("/{key_uuid}/enable")
async def enable_key(
    key_uuid: UUID, op: Operator, kms: KmsDep, session: SessionDep
) -> KeyDetailOut:
    return await _set_status(key_uuid, True, StatusIn(), op, kms, session)


@router.put("/{key_uuid}/callers")
async def put_callers(
    key_uuid: UUID,
    body: CallersPut,
    op: Operator,
    kms: KmsDep,
    session: SessionDep,
) -> KeyDetailOut:
    key = await _load(kms, session, key_uuid)
    added, removed = await GrantService(session).replace(
        key.key_uuid, body.callers, op.operator_uuid
    )
    audit = AuditLog(session)
    meta = operator_meta(kms, op)
    for caller, ops in removed.items():
        audit.record(
            meta,
            AuditAction.REVOKE,
            key_uuid=key.key_uuid,
            key_code=key.code,
            params={"caller": caller, "ops": ops},
        )
    for caller, ops in added.items():
        audit.record(
            meta,
            AuditAction.GRANT,
            key_uuid=key.key_uuid,
            key_code=key.code,
            params={"caller": caller, "ops": ops},
        )
    return await _detail(kms, session, key)


async def _version_op(
    key_uuid: UUID,
    n: int,
    action: AuditAction,
    op: OperatorStamp,
    kms: KmsDep,
    session: SessionDep,
    *,
    days: int | None = None,
) -> KeyDetailOut:
    now = utcnow()
    life = kms.lifecycle(session)
    if action is AuditAction.VERSION_DISABLE:
        key, v = await life.disable(key_uuid, n, op.operator_uuid, now)
    elif action is AuditAction.VERSION_ENABLE:
        key, v = await life.enable(key_uuid, n, op.operator_uuid, now)
    elif action is AuditAction.SCHEDULE_DESTROY:
        assert days is not None
        key, v = await life.schedule_destroy(key_uuid, n, days, op.operator_uuid, now)
    else:
        key, v = await life.cancel_destroy(key_uuid, n, op.operator_uuid, now)
    params: dict[str, Any] = {}
    if v.destroy_after:
        params = {"days": days, "destroy_after": v.destroy_after.isoformat()}
    AuditLog(session).record(
        operator_meta(kms, op),
        action,
        key_uuid=key.key_uuid,
        key_code=key.code,
        version=n,
        params=params,
        at=now,
    )
    return await _detail(kms, session, key)


@router.post("/{key_uuid}/versions/{n}/disable")
async def disable_version(
    key_uuid: UUID, n: int, op: Operator, kms: KmsDep, session: SessionDep
) -> KeyDetailOut:
    return await _version_op(key_uuid, n, AuditAction.VERSION_DISABLE, op, kms, session)


@router.post("/{key_uuid}/versions/{n}/enable")
async def enable_version(
    key_uuid: UUID, n: int, op: Operator, kms: KmsDep, session: SessionDep
) -> KeyDetailOut:
    return await _version_op(key_uuid, n, AuditAction.VERSION_ENABLE, op, kms, session)


@router.post("/{key_uuid}/versions/{n}/schedule-destroy")
async def schedule_destroy(
    key_uuid: UUID,
    n: int,
    body: DestroyIn,
    op: Operator,
    kms: KmsDep,
    session: SessionDep,
) -> KeyDetailOut:
    key = await _load(kms, session, key_uuid)
    if body.confirm.strip() != key.code:
        raise Invalid("CONFIRM_MISMATCH", t("key.confirmMismatch"))
    return await _version_op(
        key_uuid,
        n,
        AuditAction.SCHEDULE_DESTROY,
        op,
        kms,
        session,
        days=body.days,
    )


@router.post("/{key_uuid}/versions/{n}/cancel-destroy")
async def cancel_destroy(
    key_uuid: UUID, n: int, op: Operator, kms: KmsDep, session: SessionDep
) -> KeyDetailOut:
    return await _version_op(key_uuid, n, AuditAction.CANCEL_DESTROY, op, kms, session)
