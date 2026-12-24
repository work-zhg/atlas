"""作用域接口（§3.2）。

GET   /v1/scopes                 列出作用域（不需要身份：配置不敏感，客户端据此知道字段）
GET   /v1/scopes/{scope}
GET   /ops/v1/scopes             运营中心看作用域（运营接口：先验签名）
POST  /ops/v1/scopes             新建（运营接口：只给运营中心）
PATCH /ops/v1/scopes/{scope}     改描述、数据权限开关、数据编码（字段不能改）

★ 作用域是产品自带的定义（多租户设计 §2）：所有租户共用，随应用版本登记（部署时用命令行
  scope add --if-missing），租户里谁都改不了；原来按 memory_scope:manage 判的管理接口移到运营接口。
"""

from __future__ import annotations

from typing import Annotated, TypedDict

from atlas_opsapi import OperatorStamp
from fastapi import APIRouter, Depends, Request

from ..instance.registry import ScopeOut, scope_view
from .deps import RegistryDep
from .schemas import ScopeCreate, ScopePatch

router = APIRouter(tags=["scopes"])


async def _operator(request: Request) -> OperatorStamp:
    return await request.app.state.ops_guard.verify(request)


OperatorDep = Annotated[OperatorStamp, Depends(_operator)]


class ScopesOut(TypedDict):
    data: list[ScopeOut]


@router.get("/v1/scopes")
async def list_scopes(registry: RegistryDep) -> ScopesOut:
    return {"data": [scope_view(s) for s in await registry.scopes()]}


@router.get("/v1/scopes/{scope}")
async def get_scope(scope: str, registry: RegistryDep) -> ScopeOut:
    return scope_view(await registry.scope(scope))


class OpsScopesOut(TypedDict):
    data: list[ScopeOut]


@router.get("/ops/v1/scopes")
async def ops_list_scopes(registry: RegistryDep, _: OperatorDep) -> OpsScopesOut:
    return {"data": [scope_view(s) for s in await registry.scopes()]}


@router.post("/ops/v1/scopes", status_code=201)
async def create_scope(body: ScopeCreate, registry: RegistryDep, op: OperatorDep) -> ScopeOut:
    row = await registry.define_scope(
        code=body.code,
        description=body.description,
        key_fields=body.key_fields,
        check_permission=body.check_permission,
        data_code=body.data_code,
        actor=op.who[:64],
    )
    return scope_view(row)


@router.patch("/ops/v1/scopes/{scope}")
async def update_scope(
    scope: str, body: ScopePatch, registry: RegistryDep, _: OperatorDep
) -> ScopeOut:
    row = await registry.update_scope(
        scope,
        description=body.description,
        check_permission=body.check_permission,
        data_code=body.data_code,
    )
    return scope_view(row)
