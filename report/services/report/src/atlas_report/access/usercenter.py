"""UserCenterGateway：本服务里唯一调用户中心的地方（防腐层，c4-model/report/code-access.html）。

    授权快照     所属企业、能不能进报表平台、操作码
    数据权限     「报表数据集」编码级、逐个授的
    数据对象     私有数据集登记（所有者 OWNER）、改名、注销；找谁申请（所有者）
    显示名       一页的人一次取
    平台企业     开通了报表平台的企业里，标着系统租户的那个（预置看板装给它）

★ 以本应用的身份调（X-Caller-App: report），带上企业和操作人（X-Tenant-Id、X-Uid）。内网免令牌。
★ 错误口径：不在这个企业 / 不存在 → 401；企业没开通 → 403；不可达、5xx → 503，一律不放行。
"""

from __future__ import annotations

import logging
import time
from uuid import UUID

import httpx
from atlas_ucclient import Fault, Level, UserCenterClient, UserCenterFault, identity_headers

from ..errors import Forbidden, NotFound, ReportError, Unauthorized, Unavailable
from .caller import GrantSnapshot

__all__ = ["UserCenterGateway"]

logger = logging.getLogger(__name__)

#: 显示名缓存多久
_NAMES_TTL_S = 300


def _error(fault: UserCenterFault) -> Exception:
    match fault.kind:
        case Fault.UNAVAILABLE:
            return Unavailable("UC_UNAVAILABLE", fault.message)
        case Fault.APP_NOT_ENABLED:
            return Forbidden(fault.code, fault.message)
        case Fault.NOT_FOUND:
            return NotFound(fault.code or "UC_NOT_FOUND", fault.message)
    return ReportError("UC_REJECTED", f"用户中心拒绝了请求：{fault.message}")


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
        #: (企业, uid) → (到期, 显示名)：看板主人这类显示名
        self._names: dict[tuple[UUID, str], tuple[float, str]] = {}

    async def aclose(self) -> None:
        await self._client.aclose()

    def _as(self, tenant: UUID, uid: str | None = None) -> UserCenterClient:
        return self._client.acting(identity_headers(self.app_code, tenant, uid))

    async def system_tenant(self) -> UUID | None:
        """平台自己的企业；还没给它开通报表平台就是 None。"""
        tenants = await self._client.acting({"X-Caller-App": self.app_code}).tenants()
        return next((UUID(t["id"]) for t in tenants if t["is_system"]), None)

    # ── 授权快照

    async def snapshot(self, uid: str, tenant: UUID) -> GrantSnapshot:
        client = self._as(tenant, uid)
        try:
            got = await client.authz(uid)
        except NotFound as exc:
            raise Unauthorized("NOT_LOGGED_IN", "请先登录") from exc
        if got.disabled:
            raise Unauthorized("ACCOUNT_DISABLED", "账号已停用")
        if got.tenant != tenant:
            raise Unauthorized("TENANT_MISMATCH", "请求头里的企业和用户所属的不一致")
        all_datasets, datasets = False, frozenset[UUID]()
        if got.can_access:
            # 一次取齐：「全部报表数据集」编码级授权 + 授给单个私有数据集的（至少只读）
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

    # ── 私有数据集的数据对象

    async def register(
        self, tenant: UUID, operator: str, dataset_uuid: UUID, name: str, owner: str
    ) -> None:
        """登记成「报表数据集」的一个数据对象，所有者是 OWNER（用户中心规定第一条授权必须有
        Owner）。"""
        try:
            await self._as(tenant, operator).register(
                self.data_code, str(dataset_uuid), name, owner
            )
        except Unavailable:
            raise
        except ReportError as exc:
            raise ReportError(
                "UC_REGISTER_FAILED", f"在用户中心登记这个私有数据集失败：{exc.message}"
            ) from exc

    async def rename(self, tenant: UUID, dataset_uuid: UUID, name: str) -> None:
        try:
            await self._as(tenant).rename(self.data_code, str(dataset_uuid), name)
        except Unavailable:
            raise
        except ReportError:
            logger.warning("用户中心改数据集名失败", exc_info=True)

    async def unregister(self, tenant: UUID, dataset_uuid: UUID) -> None:
        """删掉这个数据对象和它上面的全部授权（没有就算了）。"""
        try:
            await self._as(tenant).drop(self.data_code, [str(dataset_uuid)])
        except Unavailable:
            raise
        except ReportError as exc:
            raise ReportError(
                "UC_UNREGISTER_FAILED", f"在用户中心注销这个数据集失败：{exc.message}"
            ) from exc

    async def owners(self, tenant: UUID, dataset_uuid: UUID) -> list[str]:
        """找谁申请：这个数据对象的所有者（显示名）。查不到就空。"""
        try:
            rows = await self._as(tenant).holders(
                self.data_code, str(dataset_uuid), min_level="OWNER"
            )
        except ReportError:
            return []
        return [h["user"]["name"] or h["user"]["account"] for h in rows]

    # ── 显示名

    async def names(self, tenant: UUID, uids: list[str]) -> dict[str, str]:
        """看板主人这类显示名：没缓存的一次取回来。查不到的（含 system 这种不是用户的）原样给 uid；
        用户中心连不上也不挡列表。"""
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
