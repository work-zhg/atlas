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
