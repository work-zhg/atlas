"""API Key（c4-model/modelgateway/code-keys.html）：同一组资源，按主体分权限和能看到什么。

GET    /api/v1/me                          能不能管理、网关地址（页面据此显示）

我的 Key（一人可以多把）
GET    /api/v1/keys/me
POST   /api/v1/keys/me                     新建（返回原文，只这一次）
PUT    /api/v1/keys/me/{id}                改用途名、模型、限额
POST   /api/v1/keys/me/{id}/reset|block|unblock
DELETE /api/v1/keys/me/{id}

全部 Key（model:manage，不返回原文）
GET    /api/v1/keys?key_type&client_type&status&q
GET    /api/v1/client-types
POST   /api/v1/client-keys                 新建客户端 Key（平台服务这类事先配好的）
PUT    /api/v1/keys/{id}                   客户端 Key：分配模型、限额；个人 Key：定限额的上限
POST   /api/v1/keys/{id}/reset             只有客户端 Key（个人 Key 重置会把原文交到管理员手上）
POST   /api/v1/keys/{id}/block|unblock     停用要填原因，持有人能看到
DELETE /api/v1/keys/{id}

客户端 Key（只有这个类型的所属应用，X-Caller-App；只在内网）
PUT|PATCH|DELETE /api/v1/keys/clients/{type}/{code}   补建（幂等）、改名、删除
GET    /api/v1/keys/clients/{type}/{code}/credential  原文和可用模型
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime
from decimal import Decimal
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Path, Query
from pydantic import BaseModel, Field

from ..auth import ClientAppDep, ManagerDep, OperatorDep
from ..db.models import GwApiKey
from ..errors import Forbidden, Invalid, NotFound
from ..keys import KeyLimits, KeyService
from ..shared.health import RouteHealth
from .deps import (
    CallsDep,
    HealthDep,
    KeysDep,
    SettingsDep,
)
from .models import callable_out
from .schemas import (
    BlockIn,
    ClientKeyIn,
    ClientKeyStatus,
    ClientTypeOut,
    InternalClientKeyOut,
    KeyIn,
    KeyOut,
    KeySecretOut,
    KeysPage,
    KeyUpdate,
    MeOut,
)
from .views import (
    key_out,
)

ClientCode = Annotated[str, Path(min_length=1, max_length=128)]


class ClientKeyName(BaseModel):
    name: str = Field(default="", max_length=200)


KeysRouter = APIRouter(prefix="/api/v1", tags=["keys"])


@KeysRouter.get("/me")
async def me(operator: OperatorDep, settings: SettingsDep) -> MeOut:
    return MeOut(
        uid=operator.uid,
        can_manage=operator.can_manage,
        gateway_url=settings.gateway_public_url or None,
    )


def _limits(body: KeyIn | KeyUpdate, current: KeyLimits | None = None) -> KeyLimits:
    """KeyUpdate 只改传了的字段；KeyIn 全部按传的。"""
    fields = (
        body.model_fields_set
        if isinstance(body, KeyUpdate)
        else {"monthly_budget", "rpm", "expires_at"}
    )

    def pick(name: str) -> Any:
        if name in fields:
            return getattr(body, name)
        return getattr(current, name) if current is not None else None

    return KeyLimits(
        monthly_budget=pick("monthly_budget"), rpm=pick("rpm"), expires_at=pick("expires_at")
    )


async def _keys_out(
    keys: KeyService, calls: CallsDep, rows: Sequence[GwApiKey], *, secret: str | None = None
) -> list[KeyOut]:
    models = await keys.registry.catalog()
    month = datetime.now(UTC).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    ids = [k.uuid for k in rows]
    spent = await calls.spent(ids, since=month)
    used = await calls.last_used(ids, since=month.replace(year=month.year - 1))
    out = [
        key_out(k, models, spent=spent.get(k.uuid, Decimal(0)), last_used=used.get(k.uuid))
        for k in rows
    ]
    if secret is not None and out:
        return [KeySecretOut(**out[0].model_dump(), secret=secret)]
    return out


@KeysRouter.get("/keys/me", response_model=list[KeyOut])
async def my_keys(operator: OperatorDep, keys: KeysDep, calls: CallsDep) -> list[KeyOut]:
    return await _keys_out(keys, calls, await keys.user_keys(UUID(operator.uid)))


@KeysRouter.post("/keys/me", response_model=KeySecretOut, status_code=201)
async def create_my_key(
    body: KeyIn, operator: OperatorDep, keys: KeysDep, calls: CallsDep
) -> KeyOut:
    key, secret = await keys.create_user_key(
        UUID(operator.uid), label=body.label, models=body.models, limits=_limits(body)
    )
    return (await _keys_out(keys, calls, [key], secret=secret))[0]


@KeysRouter.put("/keys/me/{key_id}", response_model=KeyOut)
async def update_my_key(
    key_id: UUID, body: KeyUpdate, operator: OperatorDep, keys: KeysDep, calls: CallsDep
) -> KeyOut:
    key = await keys.user_key(UUID(operator.uid), key_id)
    await keys.update(
        key,
        label=body.label,
        models=body.models,
        limits=_limits(body, KeyLimits.of(key)),
        actor=operator.uid,
    )
    return (await _keys_out(keys, calls, [key]))[0]


@KeysRouter.post("/keys/me/{key_id}/reset", response_model=KeySecretOut)
async def reset_my_key(
    key_id: UUID, operator: OperatorDep, keys: KeysDep, calls: CallsDep
) -> KeyOut:
    key = await keys.user_key(UUID(operator.uid), key_id)
    secret = await keys.reset(key, actor=operator.uid)
    return (await _keys_out(keys, calls, [key], secret=secret))[0]


@KeysRouter.post("/keys/me/{key_id}/block", response_model=KeyOut)
async def block_my_key(
    key_id: UUID, operator: OperatorDep, keys: KeysDep, calls: CallsDep
) -> KeyOut:
    key = await keys.user_key(UUID(operator.uid), key_id)
    await keys.block(key, reason="本人停用", actor=operator.uid)
    return (await _keys_out(keys, calls, [key]))[0]


@KeysRouter.post("/keys/me/{key_id}/unblock", response_model=KeyOut)
async def unblock_my_key(
    key_id: UUID, operator: OperatorDep, keys: KeysDep, calls: CallsDep
) -> KeyOut:
    key = await keys.user_key(UUID(operator.uid), key_id)
    if key.block_reason and key.block_reason != "本人停用":
        raise Forbidden("这把 Key 是管理员停用的，请联系模型管理员")
    await keys.unblock(key, actor=operator.uid)
    return (await _keys_out(keys, calls, [key]))[0]


@KeysRouter.delete("/keys/me/{key_id}")
async def delete_my_key(key_id: UUID, operator: OperatorDep, keys: KeysDep) -> dict[str, bool]:
    await keys.delete(await keys.user_key(UUID(operator.uid), key_id), actor=operator.uid)
    return {"deleted": True}


@KeysRouter.get("/keys", response_model=KeysPage)
async def list_keys(
    _: ManagerDep,
    keys: KeysDep,
    calls: CallsDep,
    key_type: Literal["user", "client"] | None = None,
    client_type: str | None = None,
    status: str | None = Query(default=None, pattern="^(pending|active|blocked)$"),
    q: str | None = None,
    limit: int = Query(default=20, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> KeysPage:
    rows, total = await keys.page(
        key_type=key_type, client_type=client_type, status=status, q=q, limit=limit, offset=offset
    )
    return KeysPage(data=await _keys_out(keys, calls, rows), total=total)


@KeysRouter.get("/client-types", response_model=list[ClientTypeOut])
async def client_types(_: ManagerDep, settings: SettingsDep) -> list[ClientTypeOut]:
    return [
        ClientTypeOut(
            code=c, apps=list(apps), default_public=c in settings.client_key_default_public
        )
        for c, apps in settings.client_type_apps().items()
    ]


@KeysRouter.post("/client-keys", response_model=KeyOut, status_code=201)
async def create_client_key(
    body: ClientKeyIn, operator: ManagerDep, keys: KeysDep, calls: CallsDep, settings: SettingsDep
) -> KeyOut:
    if body.client_type not in settings.client_types:
        raise Invalid(f"没有登记的客户端类型：{body.client_type}")
    key, created = await keys.ensure_client(
        client_type=body.client_type,
        client_code=body.client_code,
        name=body.name.strip(),
        actor=operator.uid,
    )
    if not created:
        raise Invalid(f"客户端 {body.client_type}:{body.client_code} 已经有 Key 了")
    await keys.update(
        key,
        label=body.label or None,
        models=body.models or None,
        limits=_limits(body),
        actor=operator.uid,
    )
    return (await _keys_out(keys, calls, [key]))[0]


@KeysRouter.put("/keys/{key_id}", response_model=KeyOut)
async def update_key(
    key_id: UUID, body: KeyUpdate, operator: ManagerDep, keys: KeysDep, calls: CallsDep
) -> KeyOut:
    key = await keys.get(key_id)
    if key.key_type == "user":
        if body.models is not None or body.label is not None:
            raise Forbidden("个人 Key 的用途和模型由本人定，管理员只能停用、删除或定限额的上限")
        await keys.cap(key, _limits(body, KeyLimits.cap_of(key)), actor=operator.uid)
    else:
        await keys.update(
            key,
            label=body.label,
            models=body.models,
            limits=_limits(body, KeyLimits.of(key)),
            actor=operator.uid,
        )
    return (await _keys_out(keys, calls, [key]))[0]


@KeysRouter.post("/keys/{key_id}/reset", response_model=KeyOut)
async def reset_key(key_id: UUID, operator: ManagerDep, keys: KeysDep, calls: CallsDep) -> KeyOut:
    key = await keys.get(key_id)
    if key.key_type != "client":
        raise Forbidden("个人 Key 只能本人重置（重置会把新原文交到管理员手上）")
    await keys.reset(key, actor=operator.uid)
    return (await _keys_out(keys, calls, [key]))[0]


@KeysRouter.post("/keys/{key_id}/block", response_model=KeyOut)
async def block_key(
    key_id: UUID, body: BlockIn, operator: ManagerDep, keys: KeysDep, calls: CallsDep
) -> KeyOut:
    key = await keys.get(key_id)
    await keys.block(key, reason=body.reason or "管理员停用", actor=operator.uid)
    return (await _keys_out(keys, calls, [key]))[0]


@KeysRouter.post("/keys/{key_id}/unblock", response_model=KeyOut)
async def unblock_key(key_id: UUID, operator: ManagerDep, keys: KeysDep, calls: CallsDep) -> KeyOut:
    key = await keys.get(key_id)
    await keys.unblock(key, actor=operator.uid)
    return (await _keys_out(keys, calls, [key]))[0]


@KeysRouter.delete("/keys/{key_id}")
async def delete_key(key_id: UUID, operator: ManagerDep, keys: KeysDep) -> dict[str, bool]:
    await keys.delete(await keys.get(key_id), actor=operator.uid)
    return {"deleted": True}


# ── 客户端 Key：所属应用自己用（智能体、知识库这类应用里的对象各一把）


async def client_view(
    keys: KeyService,
    health: RouteHealth,
    client_type: str,
    client_code: str,
    *,
    reveal: bool = False,
) -> InternalClientKeyOut:
    """状态和可用模型 = 有效模型里启用的（客户端 Key 不看用户中心的授权）。reveal：带原文。"""
    key = await keys.client_key(client_type, client_code)
    if key is None:
        raise NotFound(
            f"客户端 {client_type}:{client_code} 还没有 Key", code="CLIENT_KEY_NOT_FOUND"
        )

    def view(status: ClientKeyStatus) -> InternalClientKeyOut:
        return InternalClientKeyOut(
            client_type=client_type, client_code=client_code, name=key.name, status=status
        )

    if key.status == "pending":
        return view("pending_models")
    if key.status == "blocked":
        return view("blocked")
    models = await keys.registry.catalog()
    usable = [models[m] for m in key.effective_models or [] if m in models and models[m].enabled]
    if not usable:
        return view("no_models")
    out = view("active")
    out.key = await keys.reveal(key) if reveal else None
    out.models = await callable_out(keys.registry, health, usable)
    return out


@KeysRouter.put("/keys/clients/{client_type}/{client_code}", response_model=InternalClientKeyOut)
async def ensure_client(
    client_type: str,
    client_code: ClientCode,
    body: ClientKeyName,
    app: ClientAppDep,
    keys: KeysDep,
    settings: SettingsDep,
    health: HealthDep,
) -> InternalClientKeyOut:
    """没有就建（幂等）。新智能体默认分配全部公有对话模型（client_key_default_public），马上能用。"""
    await keys.ensure_client(
        client_type=client_type,
        client_code=client_code,
        name=body.name.strip(),
        actor=app.actor,
        default_public=client_type in settings.client_key_default_public,
    )
    return await client_view(keys, health, client_type, client_code)


@KeysRouter.patch("/keys/clients/{client_type}/{client_code}", response_model=InternalClientKeyOut)
async def rename_client(
    client_type: str,
    client_code: ClientCode,
    body: ClientKeyName,
    _: ClientAppDep,
    keys: KeysDep,
    health: HealthDep,
) -> InternalClientKeyOut:
    """对象改名时同步。"""
    key = await keys.client_key(client_type, client_code)
    if key is None:
        raise NotFound("客户端 Key 不存在", code="CLIENT_KEY_NOT_FOUND")
    await keys.rename_client(key, body.name.strip() or client_code)
    return await client_view(keys, health, client_type, client_code)


@KeysRouter.delete("/keys/clients/{client_type}/{client_code}")
async def delete_client(
    client_type: str, client_code: ClientCode, app: ClientAppDep, keys: KeysDep
) -> dict[str, bool]:
    """对象删除时。没有也算成功。"""
    key = await keys.client_key(client_type, client_code)
    if key is None:
        return {"deleted": False}
    await keys.delete(key, actor=app.actor)
    return {"deleted": True}


@KeysRouter.get(
    "/keys/clients/{client_type}/{client_code}/credential", response_model=InternalClientKeyOut
)
async def client_credential(
    client_type: str, client_code: ClientCode, _: ClientAppDep, keys: KeysDep, health: HealthDep
) -> InternalClientKeyOut:
    """★ 唯一返回客户端 Key 原文的地方（只有 active 时给）。只在内网：外网网关不转发
    /keys/clients/，经它来的请求 X-Caller-App 也只会是 gateway。"""
    return await client_view(keys, health, client_type, client_code, reveal=True)
