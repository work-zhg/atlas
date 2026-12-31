from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Protocol
from uuid import UUID

import httpx
from atlas_dataviews import DATA_TYPE
from atlas_ucclient import Grant, UserCenterClient, UserCenterFault, identity_headers

from ..errors import Unavailable
from ..i18n import t

__all__ = ["Tenant", "UserCenterViews", "ViewGrants"]

APP = "dataplatform"


@dataclass(frozen=True)
class Tenant:
    tenant_uuid: UUID
    platform: bool
    admin: str | None


class ViewGrants(Protocol):
    async def tenants(self) -> list[Tenant]: ...

    async def register(self, tenant: Tenant, views: Mapping[str, str]) -> None: ...


def _error(fault: UserCenterFault) -> Exception:
    return Unavailable("USERCENTER_REFUSED", fault.message)


class UserCenterViews:
    def __init__(self, base_url: str, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._client = UserCenterClient(
            base_url,
            app_name="数据平台",
            identity=lambda: {"X-Caller-App": APP},
            to_error=_error,
            transport=transport,
        )

    async def aclose(self) -> None:
        await self._client.aclose()

    async def tenants(self) -> list[Tenant]:
        return [
            Tenant(UUID(row["id"]), row["is_system"], row.get("admin_id"))
            for row in await self._client.tenants()
        ]

    async def register(self, tenant: Tenant, views: Mapping[str, str]) -> None:
        if tenant.admin is None:
            raise Unavailable("TENANT_WITHOUT_ADMIN", t("tenant.noAdmin"))
        owner = Grant.user("OWNER", tenant.admin)
        client = self._client.acting(identity_headers(APP, tenant.tenant_uuid))
        await client.write(DATA_TYPE, {name: [owner] for name in views}, names=views)
