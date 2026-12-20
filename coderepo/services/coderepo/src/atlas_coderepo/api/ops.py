"""运营接口（/ops/v1）：租户的创建、删除。只给运营中心（先验签名）。

    PUT    /ops/v1/tenants/{tenant}   创建：不用准备任何数据（实例由租户的管理员自己接入）
    DELETE /ops/v1/tenants/{tenant}   删除：分批删本租户的账号对应和实例（子表在前）；
                                      实例上的东西一样不动。
                                      用户中心里「代码仓库实例」的数据对象随用户中心删租户一起删

★ 业务系统不知道租户状态：租户停用、到期后，用户中心对这个租户的人一律返回无权限。
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

from atlas_opsapi import OpsGuard, OpsRoutes, TenantLifecycle
from fastapi import FastAPI

from ..db.models import Account, Base, Instance
from ..db.session import get_sessionmaker
from ..params import coderepo_config
from ..settings import get_settings

__all__ = ["CodeRepoTenantLifecycle", "mount_ops"]


class CodeRepoTenantLifecycle(TenantLifecycle):
    purge_order = (Account, Instance)

    def __init__(self) -> None:
        super().__init__(get_sessionmaker(), base=Base)

    async def create(self, tenant_uuid: UUID, params: dict[str, Any]) -> None:
        return None


def mount_ops(app: FastAPI) -> None:
    settings = get_settings()
    key = settings.ops_api_key.get_secret_value() if settings.ops_api_key else None
    OpsRoutes.mount(app, OpsGuard(key), CodeRepoTenantLifecycle(), config=coderepo_config())
