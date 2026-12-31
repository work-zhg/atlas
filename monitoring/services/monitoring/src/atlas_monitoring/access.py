from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from uuid import UUID

import httpx
from atlas_dataviews import Asker
from atlas_tenancy import TenantScope, parse_tenant
from atlas_ucclient import (
    Fault,
    PlatformCompany,
    Snapshots,
    UserCenterClient,
    UserCenterFault,
    identity_headers,
)

from .errors import Forbidden, MonitoringError, NotFound, Unauthorized, Unavailable
from .i18n import t
from .settings import MonitoringSettings

__all__ = ["CONFIGURE", "PLATFORM_CONFIGURE", "AccessControl", "Member"]

CONFIGURE = "alert:manage"
PLATFORM_CONFIGURE = "platform_alert:manage"


@dataclass(frozen=True)
class Member:
    tenant_uuid: UUID
    uid: str
    name: str
    configures: bool
    platform: bool

    @property
    def asker(self) -> Asker:
        return Asker(self.tenant_uuid, self.uid, self.platform)

    def must_configure(self) -> None:
        if not self.configures:
            raise Forbidden("ALERT_FORBIDDEN", t("access.noRole"))

    def must_run_platform(self) -> None:
        if not self.platform:
            raise Forbidden("PLATFORM_ONLY", t("access.platformOnly"))


class AccessControl:
    def __init__(
        self, settings: MonitoringSettings, *, transport: httpx.AsyncBaseTransport | None = None
    ) -> None:
        self._settings = settings
        self.uc = UserCenterClient(
            lambda: settings.uc_base_url,
            app_name="监控告警",
            identity=lambda: {"X-Caller-App": settings.uc_app_code},
            to_error=_error,
            transport=transport,
        )
        self.platform = PlatformCompany(self.uc)
        self._snapshots = Snapshots(lambda: settings.authz_ttl_s)

    async def aclose(self) -> None:
        await self.uc.aclose()

    async def member(self, headers: Mapping[str, str]) -> Member:
        uid = (headers.get("x-uid") or "").strip()
        tenant = parse_tenant(headers.get("x-tenant-id"))
        if not uid or tenant is None:
            raise Unauthorized("NOT_LOGGED_IN", t("access.signInFirst"))
        client = self.uc.acting(identity_headers(self._settings.uc_app_code, tenant, uid))
        snap = await self._snapshots.of(client, uid, tenant)
        if snap.tenant != tenant:
            raise Unauthorized("TENANT_MISMATCH", t("access.tenantMismatch"))
        if snap.disabled:
            raise Unauthorized("ACCOUNT_DISABLED", t("access.accountDisabled"))
        if not snap.can_access:
            raise Forbidden("APP_FORBIDDEN", t("access.notEnabled"))
        TenantScope.bind(tenant)
        platform = PLATFORM_CONFIGURE in snap.operations and await self.platform.find() == tenant
        return Member(
            tenant,
            uid,
            snap.name,
            configures=platform or CONFIGURE in snap.operations,
            platform=platform,
        )


def _error(fault: UserCenterFault) -> MonitoringError:
    match fault.kind:
        case Fault.UNAVAILABLE:
            return Unavailable("UC_UNAVAILABLE", t("access.ucUnavailable"))
        case Fault.NOT_FOUND:
            return NotFound("UC_NOT_FOUND", t("access.userMissing"))
        case Fault.APP_NOT_ENABLED:
            return Forbidden("APP_FORBIDDEN", fault.message)
    return MonitoringError("UC_REJECTED", fault.message)
