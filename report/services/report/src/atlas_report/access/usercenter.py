from __future__ import annotations

import logging
import time
from uuid import UUID

import httpx
from atlas_ucclient import Fault, Level, UserCenterClient, UserCenterFault, identity_headers

from ..errors import Forbidden, NotFound, ReportError, Unauthorized, Unavailable
from ..i18n import t
from .caller import GrantSnapshot

__all__ = ["UserCenterGateway"]

logger = logging.getLogger(__name__)

_NAMES_TTL_S = 300


def _error(fault: UserCenterFault) -> Exception:
    match fault.kind:
        case Fault.UNAVAILABLE:
            return Unavailable("UC_UNAVAILABLE", fault.message)
        case Fault.APP_NOT_ENABLED:
            return Forbidden(fault.code, fault.message)
        case Fault.NOT_FOUND:
            return NotFound(fault.code or "UC_NOT_FOUND", fault.message)
    return ReportError("UC_REJECTED", t("uc.refused", message=fault.message))


class UserCenterGateway:
    def __init__(
        self,
        base_url: str,
        *,
        app_code: str,
        data_code: str,
        timeout: float = 10.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.app_code = app_code
        self.data_code = data_code
        self._client = UserCenterClient(
            base_url, app_name="报表平台", to_error=_error, timeout=timeout, transport=transport
        )
        self._names: dict[tuple[UUID, str], tuple[float, str]] = {}

    async def aclose(self) -> None:
        await self._client.aclose()

    def _as(self, tenant: UUID, uid: str | None = None) -> UserCenterClient:
        return self._client.acting(identity_headers(self.app_code, tenant, uid))

    async def system_tenant(self) -> UUID | None:
        tenants = await self._client.acting({"X-Caller-App": self.app_code}).tenants()
        return next((UUID(t["id"]) for t in tenants if t["is_system"]), None)

    async def snapshot(self, uid: str, tenant: UUID) -> GrantSnapshot:
        client = self._as(tenant, uid)
        try:
            got = await client.authz(uid)
        except NotFound as exc:
            raise Unauthorized("NOT_LOGGED_IN", t("common.signInFirst")) from exc
        if got.disabled:
            raise Unauthorized("ACCOUNT_DISABLED", t("common.accountDisabled"))
        if got.tenant != tenant:
            raise Unauthorized("TENANT_MISMATCH", t("uc.otherTenant"))
        all_datasets, datasets = False, frozenset[UUID]()
        if got.can_access:
            found = await client.accessible_by(self.data_code, uid)
            all_datasets = Level.of(found.type_level) >= Level.READ
            datasets = frozenset(UUID(i) for i in found.items)
        return GrantSnapshot(
            tenant_uuid=tenant,
            name=got.name,
            account=got.account,
            can_access=got.can_access,
            operations=got.operations,
            all_datasets=all_datasets,
            datasets=datasets,
        )

    async def register(
        self, tenant: UUID, operator: str, dataset_uuid: UUID, name: str, owner: str
    ) -> None:
        try:
            await self._as(tenant, operator).register(
                self.data_code, str(dataset_uuid), name, owner
            )
        except Unavailable:
            raise
        except ReportError as exc:
            raise ReportError(
                "UC_REGISTER_FAILED", t("uc.registerFailed", message=exc.message)
            ) from exc

    async def rename(self, tenant: UUID, dataset_uuid: UUID, name: str) -> None:
        try:
            await self._as(tenant).rename(self.data_code, str(dataset_uuid), name)
        except Unavailable:
            raise
        except ReportError:
            logger.warning("用户中心改数据集名失败", exc_info=True)

    async def unregister(self, tenant: UUID, dataset_uuid: UUID) -> None:
        try:
            await self._as(tenant).drop(self.data_code, [str(dataset_uuid)])
        except Unavailable:
            raise
        except ReportError as exc:
            raise ReportError(
                "UC_UNREGISTER_FAILED", t("uc.unregisterFailed", message=exc.message)
            ) from exc

    async def owners(self, tenant: UUID, dataset_uuid: UUID) -> list[str]:
        try:
            rows = await self._as(tenant).holders(
                self.data_code, str(dataset_uuid), min_level="OWNER"
            )
        except ReportError:
            return []
        return [h["user"]["name"] or h["user"]["account"] for h in rows]

    async def names(self, tenant: UUID, uids: list[str]) -> dict[str, str]:
        now = time.monotonic()
        wanted = [u for u in dict.fromkeys(uids) if u]
        out = {
            u: hit[1]
            for u in wanted
            if (hit := self._names.get((tenant, u))) is not None and hit[0] > now
        }
        missing = [u for u in wanted if u not in out]
        try:
            found = await self._as(tenant).users(missing)
        except ReportError:
            logger.warning("取显示名失败", exc_info=True)
            return {u: out.get(u, u) for u in wanted}
        if len(self._names) > 10_000:
            self._names.clear()
        for u in missing:
            user = found.get(u)
            out[u] = (user["name"] or user["account"]) if user else u
            self._names[(tenant, u)] = (now + _NAMES_TTL_S, out[u])
        return {u: out[u] for u in wanted}
