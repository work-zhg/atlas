from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query

from ..access.authorization import Operator
from ..access.holder import HolderCheck
from ..db.models import ApiKey, KeyStatus
from ..errors import Forbidden, Invalid, NotFound
from ..i18n import t
from ..keys.service import ApiKeys
from .board import uid_of
from .deps import HoldersDep, KeysDep, ManagerDep, OperatorDep, SessionDep, verified_tenant
from .schemas import KeyOut, KeyPageOut, KeySecretOut
from .views import key_out

router = APIRouter(prefix="/api/v1/keys", tags=["keys"], dependencies=[Depends(verified_tenant)])


async def _mine(keys: ApiKeys, operator: Operator) -> ApiKey:
    uid = uid_of(operator)
    key = await keys.user_key(uid) if uid is not None else None
    if key is None or not key.issued:
        raise NotFound(t("key.noUserKey"))
    return key


async def _with_holder(key: ApiKey, holders: HolderCheck) -> KeyOut:
    return key_out(key, holder_active=(await holders.active([key])).get(key.uuid))


@router.get("/me", response_model=KeyOut | None)
async def my_key(operator: OperatorDep, keys: KeysDep, holders: HoldersDep) -> KeyOut | None:
    uid = uid_of(operator)
    key = await keys.user_key(uid) if uid is not None else None
    return await _with_holder(key, holders) if key is not None and key.issued else None


@router.post("/me", response_model=KeySecretOut, status_code=201)
async def create_my_key(operator: OperatorDep, keys: KeysDep, session: SessionDep) -> KeySecretOut:
    """每人一把。原文只在这次返回；之前已经授权过的服务，建好就能用。"""
    uid = uid_of(operator)
    if uid is None:
        raise Invalid(t("key.notUser"))
    key, secret = await keys.apply(uid, actor=operator.uid)
    await session.commit()
    return KeySecretOut(**key_out(key).model_dump(), secret=secret)


@router.post("/me/reset", response_model=KeySecretOut)
async def reset_my_key(operator: OperatorDep, keys: KeysDep, session: SessionDep) -> KeySecretOut:
    """旧的立即失效，能用的服务不变。"""
    key = await _mine(keys, operator)
    secret = await keys.reset(key, actor=operator.uid)
    await session.commit()
    return KeySecretOut(**key_out(key).model_dump(), secret=secret)


@router.post("/me/block", response_model=KeyOut)
async def block_my_key(operator: OperatorDep, keys: KeysDep, session: SessionDep) -> KeyOut:
    key = await _mine(keys, operator)
    await keys.block(key, actor=operator.uid)
    await session.commit()
    return key_out(key)


@router.post("/me/unblock", response_model=KeyOut)
async def unblock_my_key(operator: OperatorDep, keys: KeysDep, session: SessionDep) -> KeyOut:
    key = await _mine(keys, operator)
    await keys.unblock(key, actor=operator.uid)
    await session.commit()
    return key_out(key)


@router.get("", response_model=KeyPageOut)
async def list_keys(
    operator: ManagerDep,
    keys: KeysDep,
    holders: HoldersDep,
    status: Annotated[KeyStatus | None, Query()] = None,
    q: str | None = None,
    limit: int = Query(default=20, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> KeyPageOut:
    """全部成员的 Key，新建的在前，自己的排在最前。智能体的 Key 由系统自己管理，不在这里。"""
    rows, total = await keys.page(
        status=status, q=q, mine=uid_of(operator), limit=limit, offset=offset
    )
    active = await holders.active(rows)
    return KeyPageOut(
        data=[key_out(k, holder_active=active.get(k.uuid)) for k in rows], total=total
    )


async def _members(keys: ApiKeys, key_id: UUID) -> ApiKey:
    key = await keys.get(key_id)
    if key.key_type != "user":
        raise Forbidden(t("key.agentManaged"))
    return key


@router.post("/{key_id}/block", response_model=KeyOut)
async def block_key(
    key_id: UUID, operator: ManagerDep, keys: KeysDep, session: SessionDep
) -> KeyOut:
    key = await _members(keys, key_id)
    await keys.block(key, actor=operator.uid)
    await session.commit()
    return key_out(key)


@router.post("/{key_id}/unblock", response_model=KeyOut)
async def unblock_key(
    key_id: UUID, operator: ManagerDep, keys: KeysDep, session: SessionDep
) -> KeyOut:
    key = await _members(keys, key_id)
    await keys.unblock(key, actor=operator.uid)
    await session.commit()
    return key_out(key)
