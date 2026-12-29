from __future__ import annotations

import logging
from uuid import UUID

import httpx
from atlas_ucclient import (
    DeptInfo,
    Fault,
    Level,
    UserCenterClient,
    UserCenterFault,
    UserDetail,
    UserInfo,
    identity_headers,
)

from ..errors import CodeRepoError, Forbidden, NotFound, Unauthorized, Unavailable
from ..i18n import t
from .actor import AuthSnapshot

__all__ = ["UserCenterGateway"]

logger = logging.getLogger(__name__)


def _error(fault: UserCenterFault) -> Exception:
    match fault.kind:
        case Fault.UNAVAILABLE:
            return Unavailable("UC_UNAVAILABLE", fault.message)
        case Fault.APP_NOT_ENABLED:
            return Forbidden(fault.code, fault.message)
        case Fault.NOT_FOUND:
            return NotFound(fault.code or "UC_NOT_FOUND", fault.message)
    return CodeRepoError("UC_REJECTED", t("userCenter.rejected", message=fault.message))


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
            base_url, app_name="代码仓库", to_error=_error, timeout=timeout, transport=transport
        )

    async def aclose(self) -> None:
        await self._client.aclose()

    def _as(self, tenant: UUID, uid: str | None = None) -> UserCenterClient:
        return self._client.acting(identity_headers(self.app_code, tenant, uid))

    async def snapshot(self, uid: str, tenant: UUID) -> AuthSnapshot:
        client = self._as(tenant, uid)
        try:
            got = await client.authz(uid)
        except NotFound as exc:
            raise Unauthorized("NOT_LOGGED_IN", t("common.signInFirst")) from exc
        if got.disabled:
            raise Unauthorized("ACCOUNT_DISABLED", t("common.accountDisabled"))
        if got.tenant != tenant:
            raise Unauthorized("TENANT_MISMATCH", t("common.tenantMismatch"))
        all_level, by_instance = (
            await self._levels(client, uid) if got.can_access else (Level.NONE, {})
        )
        return AuthSnapshot(
            name=got.name,
            account=got.account,
            can_access=got.can_access,
            all_level=all_level,
            by_instance=by_instance,
        )

    async def _levels(self, client: UserCenterClient, uid: str) -> tuple[Level, dict[UUID, Level]]:
        found = await client.accessible_by(self.data_code, uid)
        levels: dict[UUID, Level] = {}
        for data_id, level in found.items.items():
            try:
                levels[UUID(data_id)] = Level.of(level)
            except ValueError:
                logger.warning("「代码仓库实例」里有不是实例编号的数据：%s", data_id)
        return Level.of(found.type_level), levels

    async def users(self, tenant: UUID) -> list[UserInfo]:
        return await self._as(tenant).all_users(types="human,digital")

    async def user(self, uid: str, tenant: UUID) -> UserDetail | None:
        return await self._as(tenant).user(uid)

    async def users_by_ids(self, tenant: UUID, uids: list[str]) -> list[UserInfo]:
        return list((await self._as(tenant).users(uids)).values())

    async def depts(self, tenant: UUID) -> list[DeptInfo]:
        try:
            return await self._as(tenant).depts()
        except CodeRepoError:
            logger.warning("取部门树失败", exc_info=True)
            return []

    async def register_instance(
        self, uid: str, tenant: UUID, instance_uuid: UUID, name: str
    ) -> None:
        try:
            await self._as(tenant, uid).register(self.data_code, str(instance_uuid), name, uid)
        except Unavailable:
            raise
        except CodeRepoError as exc:
            raise CodeRepoError(
                "UC_REGISTER_FAILED", t("userCenter.registerFailed", message=exc.message)
            ) from exc

    async def rename_instance(self, tenant: UUID, instance_uuid: UUID, name: str) -> None:
        try:
            await self._as(tenant).rename(self.data_code, str(instance_uuid), name)
        except Unavailable:
            raise
        except CodeRepoError:
            logger.warning("用户中心改实例名失败", exc_info=True)

    async def drop_instance(self, tenant: UUID, instance_uuid: UUID) -> None:
        try:
            await self._as(tenant).drop(self.data_code, [str(instance_uuid)])
        except Unavailable:
            raise
        except CodeRepoError:
            logger.warning("用户中心删实例数据失败", exc_info=True)
