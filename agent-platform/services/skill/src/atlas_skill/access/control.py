from __future__ import annotations

from collections.abc import Collection, Mapping
from dataclasses import dataclass, field
from uuid import UUID

from ..errors import Unauthorized
from ..i18n import t
from .usercenter import UserCenterGateway

__all__ = [
    "AUDIT_VIEW",
    "SKILL_REVIEW",
    "SKILL_UPLOAD",
    "AccessControl",
    "Principal",
]

SKILL_UPLOAD = "skill:upload"
SKILL_REVIEW = "skill:review"
AUDIT_VIEW = "audit:view"

_FORWARD = {"x-uid": "X-Uid", "x-auth-uid": "X-Auth-Uid", "x-tenant-id": "X-Tenant-Id"}


@dataclass(frozen=True)
class Principal:
    user: str
    operations: frozenset[str] = field(default_factory=frozenset)

    def has_any(self, *ops: str) -> bool:
        return any(op in self.operations for op in ops)


def _identity(headers: Mapping[str, str]) -> dict[str, str]:
    return {out: headers[name] for name, out in _FORWARD.items() if headers.get(name)}


class AccessControl:
    def __init__(self, uc: UserCenterGateway) -> None:
        self._uc = uc

    async def principal(self, headers: Mapping[str, str], tenant: UUID) -> Principal | None:
        uid = (headers.get("x-uid") or "").strip()
        if not uid:
            return None
        auth_uid = (headers.get("x-auth-uid") or "").strip() or uid
        snap = await self._uc.authz(auth_uid, tenant, _identity(headers))
        if snap.tenant is not None and snap.tenant != tenant:
            raise Unauthorized(t("common.tenantMismatch"))
        return Principal(user=uid, operations=snap.operations)

    async def names(self, headers: Mapping[str, str], uids: Collection[str]) -> dict[str, str]:
        return await self._uc.names(uids, _identity(headers))
