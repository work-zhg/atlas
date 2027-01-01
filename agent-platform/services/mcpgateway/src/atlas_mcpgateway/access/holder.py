from __future__ import annotations

from collections.abc import Collection
from uuid import UUID

from ..db.models import ApiKey
from ..errors import GatewayError, Unavailable
from ..i18n import t
from .usercenter import UserCenter

__all__ = ["HolderCheck", "HolderInactive"]


class HolderInactive(Exception):
    pass


class HolderCheck:
    def __init__(self, uc: UserCenter) -> None:
        self._uc = uc

    async def require(self, key: ApiKey) -> None:
        if key.holder is None:
            if key.moved:
                raise HolderInactive(t("call.holderMissing"))
            return
        try:
            snap = await self._uc.authz(str(key.holder), key.tenant_uuid)
        except Unavailable:
            raise
        except GatewayError as exc:
            raise HolderInactive(t("call.holderInactive")) from exc
        if not snap.can_access:
            raise HolderInactive(t("call.companyInactive"))

    async def active(self, keys: Collection[ApiKey]) -> dict[UUID, bool]:
        holders = {k.uuid: str(k.holder) for k in keys if k.holder is not None}
        if not holders:
            return {}
        try:
            people = await self._uc.users(set(holders.values()))
        except Unavailable:
            return {}
        active = {uid for uid, user in people.items() if user["status"] == "active"}
        return {key: holder in active for key, holder in holders.items()}
