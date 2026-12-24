"""模型与线路（c4-model/modelgateway/code-catalog.html）。改动要 model:manage。

    GET    /api/v1/models                      按调用主体：应用（X-Caller-App）拿可调用目录；
                                               管理员拿全部（含线路和状态）；普通员工拿自己能选的
    POST   /api/v1/models                      登记（至少一条线路）
    GET    /api/v1/models/{id}
    PUT    /api/v1/models/{id}                 修改（含线路）
    POST   /api/v1/models/{id}/enable|disable
    DELETE /api/v1/models/{id}
    GET|POST /api/v1/models/{id}/grants        私有模型的授权
    DELETE /api/v1/models/{id}/grants/{acl}
    GET    /api/v1/models/{id}/holders         实际能用的人
    GET    /api/v1/param-catalog               登记模型、加线路时要的：通用参数、可选的参数写法

★ 授权写的是用户中心的数据权限，本服务只转交：操作人交给用户中心（operator_id）。
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any
from uuid import UUID

from fastapi import APIRouter

from ..auth import CallerApp, ManagerDep, Operator, OperatorDep, PrincipalDep
from ..db.models import GwModel
from ..errors import Invalid
from ..keys import KeyService
from ..market import MarketService
from ..perms import Grant, Permissions
from ..registry import ModelInput, ModelRegistry, RouteInput
from ..shared.health import RouteHealth
from ..shared.kernel import Price
from ..styles import StyleService
from .deps import (
    HealthDep,
    KeysDep,
    PermsDep,
    RegistryDep,
)
from .schemas import (
    GrantIn,
    GrantOut,
    InternalModelOut,
    ModelIn,
    ModelOut,
    ModelUpdate,
    ParamCatalogOut,
)
from .views import (
    caps_from_io,
    generic_keys_out,
    grant_out,
    internal_model_out,
    market_model_out,
    market_states,
    model_out,
    model_status,
    route_states,
    style_out,
)

ModelsRouter = APIRouter(prefix="/api/v1", tags=["models"])


def _model_input(body: ModelUpdate) -> ModelInput:
    return ModelInput(
        display_name=body.display_name.strip(),
        visibility=body.visibility,
        description=body.description,
        caps=caps_from_io(body.caps) if body.caps is not None else None,
        price=Price(
            body.price.input,
            body.price.cache_hit,
            body.price.output,
            body.price.cache_write,
        ),
        enabled=body.enabled,
        routes=[
            RouteInput(
                r.account_id, r.upstream_model.strip(), r.priority, r.weight, r.param_style.strip()
            )
            for r in body.routes
        ],
    )


def _grants(items: list[GrantIn]) -> list[Grant]:
    return [Grant("READ", g.subject_type, g.subject_id, g.include_sub) for g in items]


async def _reader_grants(perms: Permissions, models: Sequence[Any]) -> dict[str, list[GrantOut]]:
    """{私有模型: 授给了谁}：全部私有模型问用户中心一次。"""
    acls = await perms.acl([m.name for m in models if m.visibility == "private"])
    return {
        name: [grant_out(a) for a in acl if str(a.get("permission")) == "READ"]
        for name, acl in acls.items()
    }


async def _models_out(
    registry: ModelRegistry,
    keys: KeyService,
    health: HealthDep,
    rows: list[GwModel],
    *,
    perms: PermsDep | None = None,
) -> list[ModelOut]:
    routes = await registry.routes([m.uuid for m in rows])
    accounts = await registry.accounts()
    flat = [r for rs in routes.values() for r in rs]
    status = await route_states(flat, accounts, health)
    grants: dict[str, list[GrantOut]] = {}
    if perms is not None:
        grants = await _reader_grants(perms, rows)
    holders = await keys.counts_by_model()
    return [
        model_out(
            m,
            routes.get(m.uuid, []),
            accounts,
            status,
            admin=True,
            grants=grants.get(m.name) if m.visibility == "private" and perms is not None else None,
            keys=holders.get(m.name, 0),
        )
        for m in rows
    ]


async def callable_out(
    registry: ModelRegistry, health: RouteHealth, rows: list[Any]
) -> list[InternalModelOut]:
    """rows：本企业登记的（GwModel）或市场模型（Adoption）。带上此刻的可用状态（按线路）。"""
    market_uuids = [m.uuid for m in rows if getattr(m, "origin", "own") == "market"]
    routes = await registry.routes([m.uuid for m in rows if m.uuid not in market_uuids])
    accounts = await registry.accounts()
    states = await route_states([r for rs in routes.values() for r in rs], accounts, health)
    market = await market_states(market_uuids, health)
    out = []
    for m in rows:
        if m.uuid in market:
            out.append(internal_model_out(m, status=model_status(m.enabled, [market[m.uuid]])))
            continue
        mine = routes.get(m.uuid) or []  # 已按优先级排好
        first = mine[0] if mine else None
        provider = (
            accounts[first.account_uuid].provider
            if first and first.account_uuid in accounts
            else ""
        )
        status = model_status(m.enabled, [states[r.uuid] for r in mine])
        out.append(internal_model_out(m, provider, status))
    return out


async def callable_catalog(registry: ModelRegistry, health: RouteHealth) -> list[InternalModelOut]:
    """本企业已登记、启用的全部模型，包括从模型市场添加的（市场模型不报上游供应商）。"""
    rows: list[Any] = [m for m in await registry.rows() if m.enabled]
    own = {m.name for m in rows}
    for name, view in (await registry.catalog()).items():
        if name not in own and getattr(view, "origin", "own") == "market" and view.enabled:
            rows.append(view)
    return await callable_out(registry, health, rows)


@ModelsRouter.get("/models", response_model=list[ModelOut] | list[InternalModelOut])
async def list_models(
    who: PrincipalDep, registry: RegistryDep, keys: KeysDep, perms: PermsDep, health: HealthDep
) -> list[ModelOut] | list[InternalModelOut]:
    """同一个目录，按调用主体给不同的内容：受信任的应用拿可调用目录（含能力规格和此刻可不可用），
    管理员拿全部（含线路、冷却状态），普通员工拿自己能选的。

    不分页：模型是管理员登记的，加上从市场添加的一共几十个；选择器和编辑器要整份。"""
    if isinstance(who, CallerApp):
        return await callable_catalog(registry, health)
    return await _models_for(who, registry, keys, perms, health)


async def _models_for(
    operator: Operator,
    registry: ModelRegistry,
    keys: KeyService,
    perms: Permissions,
    health: RouteHealth,
) -> list[ModelOut]:
    rows = await registry.rows()
    # 从模型市场添加的：和本企业登记的放在同一张表里（来源标「模型市场」）
    market = await MarketService(registry.session).views()
    if operator.can_manage:
        own = await _models_out(registry, keys, health, rows, perms=perms)
        return own + await _market_out(market, keys, perms)
    # 普通用户：能选进自己 Key 的（公有 + 授权给自己或所在部门的私有），停用的不显示
    usable = await keys.subjects.usable(operator.auth_uid)
    out = []
    for m in rows:
        if not m.enabled:
            continue
        if m.visibility == "public" or usable.allows(m.name):
            view = model_out(
                m,
                [],
                {},
                {},
                admin=False,
                access="public" if m.visibility == "public" else "granted",
            )
            out.append(view)
    for v in market:
        if v.enabled and (v.visibility == "public" or usable.allows(v.name)):
            out.append(
                market_model_out(v, access="public" if v.visibility == "public" else "granted")
            )
    return out


async def _market_out(views: list[Any], keys: KeyService, perms: Permissions) -> list[ModelOut]:
    holders = await keys.counts_by_model()
    grants = await _reader_grants(perms, views)
    return [
        market_model_out(v, grants=grants.get(v.name), keys=holders.get(v.name, 0)) for v in views
    ]


@ModelsRouter.get("/param-catalog", response_model=ParamCatalogOut)
async def param_catalog(_: OperatorDep, registry: RegistryDep) -> ParamCatalogOut:
    rows = await StyleService(registry.session).rows()
    return ParamCatalogOut(generic=generic_keys_out(), styles=[style_out(r) for r in rows])


@ModelsRouter.post("/models", response_model=ModelOut, status_code=201)
async def create_model(
    body: ModelIn,
    operator: ManagerDep,
    registry: RegistryDep,
    keys: KeysDep,
    perms: PermsDep,
    health: HealthDep,
) -> ModelOut:
    row = await registry.create(
        body.name, _model_input(body), grants=_grants(body.grants), actor=operator.uid
    )
    return (await _models_out(registry, keys, health, [row], perms=perms))[0]


@ModelsRouter.get("/models/{model_id}", response_model=ModelOut)
async def get_model(
    model_id: UUID,
    operator: ManagerDep,
    registry: RegistryDep,
    keys: KeysDep,
    perms: PermsDep,
    health: HealthDep,
) -> ModelOut:
    return (await _models_out(registry, keys, health, [await registry.get(model_id)], perms=perms))[
        0
    ]


@ModelsRouter.put("/models/{model_id}", response_model=ModelOut)
async def update_model(
    model_id: UUID,
    body: ModelUpdate,
    operator: ManagerDep,
    registry: RegistryDep,
    keys: KeysDep,
    perms: PermsDep,
    health: HealthDep,
) -> ModelOut:
    row = await registry.get(model_id)
    if await registry.update(row, _model_input(body), actor=operator.uid):
        # 公有 ↔ 私有：勾选了它的用户 Key 的有效模型会变
        await keys.refresh_after(await keys.containing(row.name))
    return (await _models_out(registry, keys, health, [row], perms=perms))[0]


@ModelsRouter.post("/models/{model_id}/enable", response_model=ModelOut)
async def enable_model(
    model_id: UUID,
    operator: ManagerDep,
    registry: RegistryDep,
    keys: KeysDep,
    perms: PermsDep,
    health: HealthDep,
) -> ModelOut:
    row = await registry.get(model_id)
    await registry.set_enabled(row, True, actor=operator.uid)
    return (await _models_out(registry, keys, health, [row], perms=perms))[0]


@ModelsRouter.post("/models/{model_id}/disable", response_model=ModelOut)
async def disable_model(
    model_id: UUID,
    operator: ManagerDep,
    registry: RegistryDep,
    keys: KeysDep,
    perms: PermsDep,
    health: HealthDep,
) -> ModelOut:
    row = await registry.get(model_id)
    await registry.set_enabled(row, False, actor=operator.uid)
    return (await _models_out(registry, keys, health, [row], perms=perms))[0]


@ModelsRouter.delete("/models/{model_id}")
async def delete_model(
    model_id: UUID, operator: ManagerDep, registry: RegistryDep, keys: KeysDep
) -> dict[str, Any]:
    row = await registry.get(model_id)
    name = row.name
    affected = await keys.containing(name)
    await registry.delete(row, actor=operator.uid)
    for k in affected:
        k.models = [m for m in k.models or [] if m != name]
        if k.key_type == "client" and not k.models and k.status == "active":
            k.status = "pending"
    await keys.refresh_after(affected)
    return {"deleted": name, "keys_updated": len(affected)}


async def _grantable(model_id: UUID, registry: ModelRegistry) -> Any:
    """授权按模型名：本企业登记的，或从模型市场添加的（列表里的 id 是市场模型的）。"""
    for view in await MarketService(registry.session).views():
        if view.uuid == model_id:
            return view
    return await registry.get(model_id)


@ModelsRouter.get("/models/{model_id}/grants", response_model=list[GrantOut])
async def list_grants(
    model_id: UUID, _: ManagerDep, registry: RegistryDep, perms: PermsDep
) -> list[GrantOut]:
    row = await _grantable(model_id, registry)
    return await _grants_out(perms, row.name)


async def _grants_out(perms: Permissions, model: str) -> list[GrantOut]:
    return [grant_out(a) for a in (await perms.acl([model]))[model]]


@ModelsRouter.post("/models/{model_id}/grants", response_model=list[GrantOut])
async def add_grants(
    model_id: UUID,
    body: list[GrantIn],
    operator: ManagerDep,
    registry: RegistryDep,
    perms: PermsDep,
    keys: KeysDep,
) -> list[GrantOut]:
    row = await _grantable(model_id, registry)
    if row.visibility != "private":
        raise Invalid("公有模型不需要授权")
    if body:
        await perms.grant(row.name, operator.uid, _grants(body))
        keys.subjects.forget()
        await keys.refresh_after(await keys.containing(row.name), fresh=True)
    return await _grants_out(perms, row.name)


@ModelsRouter.delete("/models/{model_id}/grants/{acl_id}")
async def revoke_grant(
    model_id: UUID,
    acl_id: str,
    operator: ManagerDep,
    registry: RegistryDep,
    perms: PermsDep,
    keys: KeysDep,
) -> dict[str, Any]:
    row = await _grantable(model_id, registry)
    await perms.revoke(acl_id, operator.uid)
    keys.subjects.forget()
    changed = await keys.refresh_after(await keys.containing(row.name), fresh=True)
    return {"revoked": acl_id, "keys_updated": changed}


@ModelsRouter.get("/models/{model_id}/holders")
async def holders(
    model_id: UUID, _: ManagerDep, registry: RegistryDep, perms: PermsDep
) -> list[dict[str, Any]]:
    row = await _grantable(model_id, registry)
    return await perms.holders(row.name)
