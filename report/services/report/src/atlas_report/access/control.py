"""AccessControl：每个请求先问它（c4-model/report/code-access.html）。

    进企业、认人    请求头的企业要和授权快照里这个人所属的一致（不一致 401）；企业没开通报表平台、
                    这个人没访问权 → 403。核对过由入口进入企业作用域，之后的读写按企业自动过滤
    报表管理员      快照里有操作码 report:manage
    能不能看数据    公开的本企业人人能看，本地判；私有的看快照（逐个授权或「全部报表数据集」）

★ 本领域不建表：人、角色、授权都以用户中心为准，不按部门、角色、创建人自己推断。
★ 快照按企业 + 人缓存 30 秒：一个看板十几张图并行取数，不放大成十几次用户中心调用。
"""

from __future__ import annotations

import time
from collections.abc import Mapping
from uuid import UUID

from atlas_tenancy import parse_tenant

from ..errors import Forbidden, Unauthorized
from .caller import Caller, DatasetRef, GrantSnapshot
from .usercenter import UserCenterGateway

__all__ = ["AccessControl", "NoDataPermission"]


class NoDataPermission(Forbidden):
    """看不了私有数据集的数：带上找谁申请（数据对象的所有者）。"""

    def __init__(self, dataset_name: str, ask: list[str]) -> None:
        who = f"，可以找 {'、'.join(ask[:3])} 申请" if ask else "，请在用户中心申请这个数据集的权限"
        super().__init__(
            "NO_DATA_PERMISSION",
            f"没有数据集「{dataset_name}」的查看权限{who}",
            dataset=dataset_name,
            ask=ask,
        )


class AccessControl:
    def __init__(self, uc: UserCenterGateway, *, ttl: float, manage_operation: str) -> None:
        self.uc = uc
        self._ttl = ttl
        self._manage = manage_operation
        self._cache: dict[tuple[str, UUID], tuple[float, GrantSnapshot]] = {}

    async def caller(self, headers: Mapping[str, str]) -> Caller:
        """请求头里的身份。企业在快照里核对；能不能进报表平台也在这里判。"""
        operator = (headers.get("x-uid") or "").strip()
        auth_uid = (headers.get("x-auth-uid") or "").strip() or operator
        tenant = parse_tenant(headers.get("x-tenant-id"))
        if not operator or tenant is None:
            # 没有身份头 = 没经网关登录：前端跳统一登录页
            raise Unauthorized("NOT_LOGGED_IN", "请先登录")
        snap = await self._snapshot(auth_uid, tenant)
        if not snap.can_access:
            raise Forbidden(
                "APP_FORBIDDEN", "你还没有使用「报表平台」的权限：请管理员在用户中心给你开通"
            )
        return Caller(
            tenant_uuid=tenant,
            auth_uid=auth_uid,
            operator_uid=operator,
            snapshot=snap,
            manage_operation=self._manage,
        )

    async def _snapshot(self, uid: str, tenant: UUID) -> GrantSnapshot:
        hit = self._cache.get((uid, tenant))
        if hit and hit[0] > time.monotonic():
            return hit[1]
        snap = await self.uc.snapshot(uid, tenant)
        if len(self._cache) > 10_000:
            self._cache.clear()
        self._cache[(uid, tenant)] = (time.monotonic() + self._ttl, snap)
        return snap

    def forget(self, uid: str, tenant: UUID) -> None:
        """新建了私有数据集：建的人成了它的所有者，下次请求重新取快照。"""
        self._cache.pop((uid, tenant), None)

    @staticmethod
    def require_manager(caller: Caller, *, what: str = "") -> None:
        if not caller.manager:
            raise Forbidden(
                "MANAGER_ONLY",
                f"{what or '这个操作'}只有报表管理员能做",
            )

    async def can_read(self, caller: Caller, ref: DatasetRef) -> None:
        """看不了就抛 NoDataPermission（带找谁申请）。公开的直接过，不问用户中心。"""
        if caller.readable(ref):
            return
        ask = await self.uc.owners(caller.tenant_uuid, ref.dataset_uuid)
        raise NoDataPermission(ref.name, ask)

    # ── 私有数据集的数据对象（数据集领域调）

    async def register(self, caller: Caller, dataset_uuid: UUID, name: str) -> None:
        """变成私有时登记，所有者是操作的人。"""
        await self.uc.register(
            caller.tenant_uuid, caller.operator_uid, dataset_uuid, name, caller.operator_uid
        )
        self.forget(caller.auth_uid, caller.tenant_uuid)

    async def rename(self, caller: Caller, dataset_uuid: UUID, name: str) -> None:
        await self.uc.rename(caller.tenant_uuid, dataset_uuid, name)

    async def unregister(self, caller: Caller, dataset_uuid: UUID) -> None:
        """改成公开或删除时注销：用户中心里对它的授权随之删掉。"""
        await self.uc.unregister(caller.tenant_uuid, dataset_uuid)

    async def names(self, caller: Caller, uids: list[str]) -> dict[str, str]:
        return await self.uc.names(caller.tenant_uuid, uids)
