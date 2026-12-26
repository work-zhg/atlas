from __future__ import annotations

from atlas_appconfig import AppConfig, ConfigRoutes, ConfigScope
from fastapi import APIRouter, Request

from ..access import AuthzCache, Level

__all__ = ["KmsConfigGuard", "config_router"]


class KmsConfigGuard:
    def __init__(self, authz: AuthzCache) -> None:
        self._authz = authz

    async def _require(self, request: Request, need: Level, what: str) -> str:
        p = await self._authz.get(request.headers)
        p.require(need, what=what)
        return p.name or p.account or str(p.uid)

    async def view(self, request: Request) -> str:
        return await self._require(request, Level.READ, "查看系统参数")

    async def edit(self, request: Request) -> str:
        return await self._require(request, Level.OWNER, "修改系统参数")


def config_router(config: AppConfig, authz: AuthzCache) -> APIRouter:
    return ConfigRoutes(
        config, KmsConfigGuard(authz), scope=ConfigScope.SYSTEM, prefix="/v1/configs"
    ).router
