from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from uuid import UUID

import httpx
from atlas_tenancy import TenantScope, parse_tenant
from atlas_ucclient import (
    Fault,
    Snapshots,
    UserCenterClient,
    UserCenterFault,
    identity_headers,
)

from ..errors import Forbidden, MonitoringError, NotFound, Unauthorized, Unavailable
from ..i18n import t
from ..settings import MonitoringSettings

__all__ = ["CHANNEL_CODE", "AccessControl", "Member", "manage_code", "view_code"]

CHANNEL_CODE = "alert_channel:manage"
_SCOPE = "_alert"
_VIEW, _MANAGE = "view", "manage"


def view_code(category: str) -> str:
    return f"{category}{_SCOPE}:{_VIEW}"


def manage_code(category: str) -> str:
    return f"{category}{_SCOPE}:{_MANAGE}"


def _categories(operations: frozenset[str], *actions: str) -> frozenset[str]:
    found = set()
    for code in operations:
        scope, _, action = code.partition(":")
        category = scope.removesuffix(_SCOPE)
        if action in actions and category and category != scope:
            found.add(category)
    return frozenset(found)


@dataclass(frozen=True)
class Member:
    tenant_uuid: UUID
    uid: str
    name: str
    sees: frozenset[str]
    manages: frozenset[str]
    channels: bool

    @classmethod
    def of(cls, tenant: UUID, uid: str, name: str, operations: frozenset[str]) -> Member:
        return cls(
            tenant,
            uid,
            name,
            sees=_categories(operations, _VIEW, _MANAGE),
            manages=_categories(operations, _MANAGE),
            channels=CHANNEL_CODE in operations,
        )

    @property
    def edits(self) -> bool:
        return bool(self.manages) or self.channels

    def must_see(self, category: str) -> None:
        if category not in self.sees:
            raise Forbidden("ALERT_FORBIDDEN", t("access.noCategory"))

    def must_manage(self, *categories: str) -> None:
        if not self.manages.issuperset(categories):
            raise Forbidden("ALERT_READ_ONLY", t("access.readOnly"))

    def must_manage_channels(self) -> None:
        if not self.channels:
            raise Forbidden("CHANNEL_FORBIDDEN", t("access.noChannels"))

    def must_edit(self) -> None:
        if not self.edits:
            raise Forbidden("ALERT_READ_ONLY", t("access.readOnly"))


class AccessControl:
    def __init__(
        self, settings: MonitoringSettings, *, transport: httpx.AsyncBaseTransport | None = None
    ) -> None:
        self._settings = settings
        self._uc = UserCenterClient(
            lambda: settings.uc_base_url,
            app_name="业务告警",
            identity=lambda: {"X-Caller-App": settings.uc_app_code},
            to_error=_error,
            transport=transport,
        )
        self._snapshots = Snapshots(lambda: settings.authz_ttl_s)

    async def aclose(self) -> None:
        await self._uc.aclose()

    async def member(self, headers: Mapping[str, str]) -> Member:
        uid = (headers.get("x-uid") or "").strip()
        tenant = parse_tenant(headers.get("x-tenant-id"))
        if not uid or tenant is None:
            raise Unauthorized("NOT_LOGGED_IN", t("access.signInFirst"))
        client = self._uc.acting(identity_headers(self._settings.uc_app_code, tenant, uid))
        snap = await self._snapshots.of(client, uid, tenant)
        if snap.tenant != tenant:
            raise Unauthorized("TENANT_MISMATCH", t("access.tenantMismatch"))
        if snap.disabled:
            raise Unauthorized("ACCOUNT_DISABLED", t("access.accountDisabled"))
        if not snap.can_access:
            raise Forbidden("APP_FORBIDDEN", t("access.notEnabled"))
        TenantScope.bind(tenant)
        return Member.of(tenant, uid, snap.name, snap.operations)

    async def companies(self) -> dict[UUID, str]:
        return {UUID(c["id"]): c["name"] for c in await self._uc.tenants()}


def _error(fault: UserCenterFault) -> MonitoringError:
    match fault.kind:
        case Fault.UNAVAILABLE:
            return Unavailable("UC_UNAVAILABLE", t("access.ucUnavailable"))
        case Fault.NOT_FOUND:
            return NotFound("UC_NOT_FOUND", t("access.userMissing"))
        case Fault.APP_NOT_ENABLED:
            return Forbidden("APP_FORBIDDEN", fault.message)
    return MonitoringError("UC_REJECTED", fault.message)
