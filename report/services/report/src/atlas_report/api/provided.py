from __future__ import annotations

from typing import Annotated, TypedDict
from uuid import UUID

from atlas_base import Versions
from atlas_opsapi import OpsGuard
from atlas_tenancy import TenantScope
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field, SecretStr

from ..connections import ConnectionDraft, DbKind, SslMode
from ..i18n import t
from .deps import ReportDep, SessionDep

__all__ = ["ProvidedConnectionRoutes", "router"]


async def verified_provider(provider: str, request: Request, rp: ReportDep) -> str:
    key = rp.settings.provider_keys.get(provider)
    if key is None:
        raise HTTPException(403, t("source.unknownProvider", provider=provider))
    await OpsGuard(key.get_secret_value()).verify(request)
    return provider


ProviderDep = Annotated[str, Depends(verified_provider)]


class ProvidedWords(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    description: str | None = Field(default=None, max_length=500)


class ProvidedConnectionIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    kind: DbKind
    host: str = Field(min_length=1, max_length=255)
    port: int = Field(ge=1, le=65535)
    database: str = Field(min_length=1, max_length=128)
    schema_: str | None = Field(default=None, alias="schema", max_length=128)
    ssl_mode: SslMode = SslMode.DISABLE
    account: str = Field(min_length=1, max_length=128)
    password: SecretStr
    description: str | None = Field(default=None, max_length=500)
    translations: dict[str, ProvidedWords] = Field(default_factory=dict)

    model_config = {"populate_by_name": True}

    def draft(self) -> ConnectionDraft:
        return ConnectionDraft(
            name=Versions(self.name, {k: v.name for k, v in self.translations.items()}),
            kind=self.kind,
            host=self.host,
            port=self.port,
            database=self.database,
            schema=self.schema_,
            ssl_mode=self.ssl_mode,
            account=self.account,
            password=self.password,
            description=self._about(),
        )

    def _about(self) -> str | None:
        if self.description is None:
            return None
        others = {k: v.description for k, v in self.translations.items() if v.description}
        return Versions(self.description, others)


class RegisteredOut(TypedDict):
    uuid: str
    server_version: str | None


class ProvidedConnectionRoutes:
    def __init__(self) -> None:
        self.router = APIRouter(
            prefix="/ops/v1/tenants/{tenant_uuid}/provided-connections", tags=["运营接口"]
        )
        self.router.add_api_route("/{provider}", self.register, methods=["PUT"])
        self.router.add_api_route("/{provider}", self.revoke, methods=["DELETE"], status_code=204)

    async def register(
        self,
        tenant_uuid: UUID,
        provider: ProviderDep,
        body: ProvidedConnectionIn,
        rp: ReportDep,
        session: SessionDep,
    ) -> RegisteredOut:
        TenantScope.bind(tenant_uuid)
        conn = await rp.connections(session).register_provided(provider, body.draft())
        return {"uuid": str(conn.conn_uuid), "server_version": conn.server_version}

    async def revoke(
        self, tenant_uuid: UUID, provider: ProviderDep, rp: ReportDep, session: SessionDep
    ) -> Response:
        TenantScope.bind(tenant_uuid)
        await rp.connections(session).revoke_provided(provider)
        return Response(status_code=204)


router = ProvidedConnectionRoutes().router
