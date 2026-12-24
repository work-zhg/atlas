"""UserCenterGateway：本服务里唯一调用户中心的地方（防腐层，c4-model/coderepo/code-access.html）。

    授权快照     能不能用「代码仓库」、所属租户、是否停用
    实例级别     「代码仓库实例」编码级 + 逐个实例
    成员目录     人、数字员工、部门；一批人（含已停用的）一次取
    数据对象     接入实例时登记（接入人是 Owner）、断开时删掉

★ 以本应用的身份调（X-Caller-App: coderepo），带上租户和操作人（X-Tenant-Id、X-Uid）。内网免令牌。
★ 错误口径：不在这个租户 / 不存在 → 401；企业没开通 → 403；不可达、5xx → 503，一律不放行。
"""

from __future__ import annotations

import logging
from uuid import UUID

import httpx
from atlas_ucclient import (
    DeptInfo,
    Fault,
    UserCenterClient,
    UserCenterFault,
    UserDetail,
    UserInfo,
    identity_headers,
)

from ..errors import CodeRepoError, Forbidden, NotFound, Unauthorized, Unavailable
from .actor import AuthSnapshot
from .levels import InstanceLevel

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
    return CodeRepoError("UC_REJECTED", f"用户中心拒绝了请求：{fault.message}")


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

    # ── 授权快照与实例级别

    async def snapshot(self, uid: str, tenant: UUID) -> AuthSnapshot:
        client = self._as(tenant, uid)
        try:
            got = await client.authz(uid)
        except NotFound as exc:
            raise Unauthorized("NOT_LOGGED_IN", "请先登录") from exc
        if got.disabled:
            raise Unauthorized("ACCOUNT_DISABLED", "账号已停用")
        if got.tenant != tenant:
            raise Unauthorized("TENANT_MISMATCH", "请求头里的租户和用户所属的不一致")
        all_level, by_instance = (
            await self._levels(client, uid) if got.can_access else (InstanceLevel.NONE, {})
        )
        return AuthSnapshot(
            name=got.name,
            account=got.account,
            can_access=got.can_access,
            all_level=all_level,
            by_instance=by_instance,
        )

    async def _levels(
        self, client: UserCenterClient, uid: str
    ) -> tuple[InstanceLevel, dict[UUID, InstanceLevel]]:
        """一次取齐：编码级授权（「全部实例」）+ 授给单个实例的。"""
        found = await client.accessible_by(self.data_code, uid)
        levels: dict[UUID, InstanceLevel] = {}
        for data_id, level in found.items.items():
            try:
                levels[UUID(data_id)] = InstanceLevel.parse(level)
            except ValueError:
                logger.warning("「代码仓库实例」里有不是实例编号的数据：%s", data_id)
        return InstanceLevel.parse(found.type_level), levels

    # ── 成员目录

    async def users(self, tenant: UUID) -> list[UserInfo]:
        """本租户（应用范围内）未停用的人和数字员工。"""
        return await self._as(tenant).all_users(types="human,digital")

    async def user(self, uid: str, tenant: UUID) -> UserDetail | None:
        """单个用户（含已停用的）。不存在、不在这个租户 → None。"""
        return await self._as(tenant).user(uid)

    async def users_by_ids(self, tenant: UUID, uids: list[str]) -> list[UserInfo]:
        """一批用户（含已停用的），一次取回；查不到的不在结果里。没有部门路径，只有部门 id。"""
        return list((await self._as(tenant).users(uids)).values())

    async def depts(self, tenant: UUID) -> list[DeptInfo]:
        """部门名只是给人看的：取不到就不显示，不挡成员列表。"""
        try:
            return await self._as(tenant).depts()
        except CodeRepoError:
            logger.warning("取部门树失败", exc_info=True)
            return []

    # ── 数据对象：一个实例一条

    async def register_instance(
        self, uid: str, tenant: UUID, instance_uuid: UUID, name: str
    ) -> None:
        """登记成「代码仓库实例」的一条数据，接入的人是它的 Owner —— 之后才能按单个实例授权
        （用户中心规定数据的第一条授权必须有 Owner）。"""
        try:
            await self._as(tenant, uid).register(self.data_code, str(instance_uuid), name, uid)
        except Unavailable:
            raise
        except CodeRepoError as exc:
            raise CodeRepoError(
                "UC_REGISTER_FAILED", f"在用户中心登记这个实例失败：{exc.message}"
            ) from exc

    async def rename_instance(self, tenant: UUID, instance_uuid: UUID, name: str) -> None:
        try:
            await self._as(tenant).rename(self.data_code, str(instance_uuid), name)
        except Unavailable:
            raise
        except CodeRepoError:
            logger.warning("用户中心改实例名失败", exc_info=True)

    async def drop_instance(self, tenant: UUID, instance_uuid: UUID) -> None:
        """删掉这条数据和它上面的全部授权（没有就算了）。"""
        try:
            await self._as(tenant).drop(self.data_code, [str(instance_uuid)])
        except Unavailable:
            raise
        except CodeRepoError:
            logger.warning("用户中心删实例数据失败", exc_info=True)
