from __future__ import annotations

from collections.abc import Callable
from uuid import UUID

from atlas_tenancy import TenantScope, parse_tenant
from atlas_ucclient import AuthzSnapshot, Snapshots, UserCenterClient
from fastapi import Request

from ..errors import Forbidden, NotFound, Unauthorized
from ..i18n import t
from .identity import Caller

__all__ = ["Authz", "verified_tenant"]


class Authz:
    def __init__(self, client: UserCenterClient, ttl_s: Callable[[], float]) -> None:
        self._client = client
        self._snapshots = Snapshots(ttl_s)

    async def of(self, auth_uid: str, tenant: UUID) -> AuthzSnapshot:
        try:
            snap = await self._snapshots.of(self._client, auth_uid, tenant)
        except NotFound as exc:
            raise Unauthorized(t("common.signInFirst")) from exc
        if snap.disabled:
            raise Unauthorized(t("common.accountDisabled"))
        return snap


async def verified_tenant(request: Request) -> UUID:
    tenant = parse_tenant(request.headers.get("x-tenant-id"))
    if tenant is None:
        raise Unauthorized(t("common.tenantHeaderMissing"))
    caller = Caller.from_headers(request.headers)
    if caller is not None:
        authz: Authz = request.app.state.authz
        snap = await authz.of(caller.auth_uid, tenant)
        if snap.tenant is not None and snap.tenant != tenant:
            raise Unauthorized(t("common.tenantMismatch"))
        if not snap.can_access:
            raise Forbidden(t("access.notAllowed"))
    TenantScope.bind(tenant)
    return tenant
