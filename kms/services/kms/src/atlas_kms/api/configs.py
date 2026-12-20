"""系统参数的管理接口 /v1/configs（应用配置库自带的五个接口：列表、查看、改值、历史、回滚）。

★ 轮换周期、销毁等待天数、审计保留期是安全策略，归 KMS 管理员管，不进运营中心：
  「全部密钥」只读能看，「全部密钥」Owner 能改。改动记在应用配置的修订历史里
  （谁、什么时候、改成什么）。
"""

from __future__ import annotations

from atlas_appconfig import AppConfig, ConfigRoutes, ConfigScope
from fastapi import APIRouter, Request

from ..access import AdminLevel, AuthzCache

__all__ = ["KmsConfigGuard", "config_router"]


class KmsConfigGuard:
    def __init__(self, authz: AuthzCache) -> None:
        self._authz = authz

    async def _require(self, request: Request, need: AdminLevel, what: str) -> str:
        p = await self._authz.get(request.headers)
        p.require(need, what=what)
        return p.name or p.account or str(p.uid)

    async def view(self, request: Request) -> str:
        return await self._require(request, AdminLevel.READ, "看系统参数")

    async def edit(self, request: Request) -> str:
        return await self._require(request, AdminLevel.OWNER, "改系统参数")


def config_router(config: AppConfig, authz: AuthzCache) -> APIRouter:
    return ConfigRoutes(
        config, KmsConfigGuard(authz), scope=ConfigScope.SYSTEM, prefix="/v1/configs"
    ).router
