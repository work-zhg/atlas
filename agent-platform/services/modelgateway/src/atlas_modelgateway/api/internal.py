"""旧路径（过渡期）：/internal/client-keys、/internal/models。

★ 新代码一律用 /api/v1/keys/clients/…（api/keys.py）和 /api/v1/models（api/models.py）。这里只为了
  平台先升级、Agent 平台和知识库还没升级的那段时间不断；它们都升级后整个文件删掉。
"""

from __future__ import annotations

from fastapi import APIRouter, Query
from pydantic import BaseModel, Field

from ..auth import CallerAppDep, PrincipalGuard
from .deps import HealthDep, KeysDep, RegistryDep, SettingsDep
from .keys import ClientKeyName, client_view, delete_client, ensure_client, rename_client
from .models import callable_catalog
from .schemas import InternalCatalogOut, InternalClientKeyOut

router = APIRouter(prefix="/internal", tags=["internal"], deprecated=True)


class ClientKeyCreate(BaseModel):
    client_type: str = Field(min_length=1, max_length=64)
    client_code: str = Field(min_length=1, max_length=128)
    name: str = Field(default="", max_length=200)


@router.post("/client-keys", response_model=InternalClientKeyOut)
async def create_client_key(
    body: ClientKeyCreate,
    keys: KeysDep,
    settings: SettingsDep,
    health: HealthDep,
    caller: CallerAppDep,
) -> InternalClientKeyOut:
    app = PrincipalGuard.require_caller_app(settings, body.client_type, caller)
    code = body.client_code.strip()
    name = ClientKeyName(name=body.name)
    await ensure_client(body.client_type, code, name, app, keys, settings, health)
    return await client_view(keys, health, body.client_type, code, reveal=True)


@router.get("/client-keys", response_model=InternalClientKeyOut)
async def get_client_key(
    keys: KeysDep,
    settings: SettingsDep,
    health: HealthDep,
    caller: CallerAppDep,
    client_type: str = Query(min_length=1),
    client_code: str = Query(min_length=1),
) -> InternalClientKeyOut:
    PrincipalGuard.require_caller_app(settings, client_type, caller)
    return await client_view(keys, health, client_type, client_code, reveal=True)


@router.patch("/client-keys", response_model=InternalClientKeyOut)
async def rename_client_key(
    body: ClientKeyCreate,
    keys: KeysDep,
    settings: SettingsDep,
    health: HealthDep,
    caller: CallerAppDep,
) -> InternalClientKeyOut:
    app = PrincipalGuard.require_caller_app(settings, body.client_type, caller)
    name = ClientKeyName(name=body.name)
    await rename_client(body.client_type, body.client_code, name, app, keys, health)
    return await client_view(keys, health, body.client_type, body.client_code, reveal=True)


@router.delete("/client-keys")
async def delete_client_key(
    keys: KeysDep,
    settings: SettingsDep,
    caller: CallerAppDep,
    client_type: str = Query(min_length=1),
    client_code: str = Query(min_length=1),
) -> dict[str, bool]:
    app = PrincipalGuard.require_caller_app(settings, client_type, caller)
    return await delete_client(client_type, client_code, app, keys)


@router.get("/models", response_model=InternalCatalogOut)
async def callable_models(registry: RegistryDep, health: HealthDep) -> InternalCatalogOut:
    return InternalCatalogOut(models=await callable_catalog(registry, health))
