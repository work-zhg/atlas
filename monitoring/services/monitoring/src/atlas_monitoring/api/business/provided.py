from __future__ import annotations

from typing import Annotated, TypedDict
from uuid import UUID

from atlas_opsapi import OpsGuard
from atlas_tenancy import TenantScope
from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field, SecretStr

from ...business import Business
from ...business.catalog import Catalog
from ...business.sources import Registration
from ...business.warehouse import Login
from ...errors import Forbidden
from ...i18n import t

__all__ = ["ProvidedRoutes"]


async def _verified(provider: str, request: Request) -> str:
    key = request.app.state.business.settings.provider_keys.get(provider)
    if key is None:
        raise Forbidden("UNKNOWN_PROVIDER", t("business.unknownProvider", provider=provider))
    await OpsGuard(key.get_secret_value()).verify(request)
    return provider


ProviderDep = Annotated[str, Depends(_verified)]


class AlertSourceIn(BaseModel):
    host: Annotated[str, Field(min_length=1, max_length=255)]
    port: Annotated[int, Field(ge=1, le=65535)]
    database: Annotated[str, Field(min_length=1, max_length=128)]
    account: Annotated[str, Field(min_length=1, max_length=128)]
    password: SecretStr


class AlertSourceOut(TypedDict):
    uuid: UUID


class ProvidedRoutes:
    def __init__(self, business: Business) -> None:
        self._b = business
        self.router = APIRouter(prefix="/ops/v1", tags=["运营接口"])
        add = self.router.add_api_route
        add("/alert-catalogs/{provider}", self.catalog, methods=["PUT"], status_code=204)
        path = "/tenants/{tenant_uuid}/alert-sources/{provider}"
        add(path, self.register, methods=["PUT"])
        add(path, self.revoke, methods=["DELETE"], status_code=204)

    async def catalog(self, provider: ProviderDep, body: Catalog) -> None:
        """有哪些数可以用来告警。整份换掉，重复推一样的没有影响。"""
        await self._b.catalogs.save(provider, body)

    async def register(
        self, tenant_uuid: UUID, provider: ProviderDep, body: AlertSourceIn
    ) -> AlertSourceOut:
        """登记这家企业告警用的只读账号；连得上才算登记成功。"""
        TenantScope.bind(tenant_uuid)
        login = Login(body.host, body.port, body.database, body.account, body.password)
        return {"uuid": await self._b.sources.register(Registration(provider, login))}

    async def revoke(self, tenant_uuid: UUID, provider: ProviderDep) -> None:
        """收回账号：之后不再查数，规则和记录留着。"""
        TenantScope.bind(tenant_uuid)
        await self._b.sources.revoke()
