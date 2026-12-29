from __future__ import annotations

from typing import Any
from uuid import UUID

from atlas_opsapi import OpsGuard, OpsRoutes, TenantLifecycle
from fastapi import FastAPI

from ..db.models import Account, Base, Instance, ManagedRepo
from ..db.session import get_sessionmaker
from ..params import coderepo_config
from ..settings import get_settings

__all__ = ["CodeRepoTenantLifecycle", "mount_ops"]


class CodeRepoTenantLifecycle(TenantLifecycle):
    purge_order = (ManagedRepo, Account, Instance)

    def __init__(self) -> None:
        super().__init__(get_sessionmaker(), base=Base)

    async def create(self, tenant_uuid: UUID, params: dict[str, Any]) -> None:
        return None


def mount_ops(app: FastAPI) -> None:
    settings = get_settings()
    key = settings.ops_api_key.get_secret_value() if settings.ops_api_key else None
    OpsRoutes.mount(app, OpsGuard(key), CodeRepoTenantLifecycle(), config=coderepo_config())
