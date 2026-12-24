"""UserCenterGateway：本服务里唯一调用户中心的地方（防腐层，c4-model/knowledge/code-access.html）。

    授权快照    操作码、能不能用 Atlas、所属租户（按 auth-uid + 租户缓存）
    数据权限    库级权限，数据编码 AtlasKnowledgeBase（perms.py）
    用户        知识集维护人姓名

以 Atlas 应用的身份调（知识库是 Atlas 的数据，数据编码登记在它名下），透传本次调用的身份请求头
（auth.IdentityRelay）。

错误只有一套口径：
    不可达、5xx、意外的 401 / 403       Unavailable（503）—— 一律不放行
    这个企业没开通、不是 Owner           Forbidden；去掉最后一个 Owner → Conflict
    没有这个人 / 这条数据                NotFound（授权快照的 401 也是：这个人不在这个租户里）
    其他                                Invalid
"""

from __future__ import annotations

from collections.abc import Collection, Sequence
from typing import Any
from uuid import UUID

import httpx
from atlas_tenancy import TENANT_HEADER
from atlas_ucclient import (
    Accessible,
    AuthzSnapshot,
    BatchCache,
    Fault,
    Snapshots,
    UserCenterClient,
    UserCenterFault,
)

from ..errors import Conflict, Forbidden, Invalid, NotFound, Unavailable
from .auth import IdentityRelay
from .perms import DATA_CODE, Grant

__all__ = ["UserCenterGateway"]

#: 租户、用户、库
type _LevelKey = tuple[str | None, str, str]
#: 租户、用户、至少什么级别
type _AccessibleKey = tuple[str | None, str, str]

_ERRORS = {
    Fault.UNAVAILABLE: Unavailable,
    Fault.APP_NOT_ENABLED: Forbidden,
    Fault.NOT_OWNER: Forbidden,
    Fault.LAST_OWNER: Conflict,
    Fault.NOT_FOUND: NotFound,
}


def _error(fault: UserCenterFault) -> Exception:
    return _ERRORS.get(fault.kind, Invalid)(fault.message)


class UserCenterGateway:
    """实现 perms.DataPermissions；另有授权快照、用户姓名。"""

    def __init__(
        self,
        base_url: str,
        *,
        snapshot_ttl_s: float = 30.0,
        data_level_ttl_s: float = 10.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._client = UserCenterClient(
            base_url,
            app_name="Agent 平台",
            identity=IdentityRelay.outbound_headers,
            to_error=_error,
            transport=transport,
        )
        self._snapshots = Snapshots(snapshot_ttl_s)
        #: 数据权限（某人对某库的级别、某人可读哪些库）：检索每次都要问，人一多用户中心扛不住
        #: （多人验证 2026-12-14 #1）。本进程改权限时清空
        self._levels: BatchCache[_LevelKey, str] = BatchCache()
        self._accessible: BatchCache[_AccessibleKey, Accessible] = BatchCache()
        self._levels_ttl = data_level_ttl_s

    async def aclose(self) -> None:
        await self._client.aclose()

    async def snapshot(self, auth_uid: str, tenant: UUID) -> AuthzSnapshot:
        """这个人在这个租户里的授权快照。不在这个租户、不存在 → NotFound。"""
        return await self._snapshots.of(self._client, auth_uid, tenant)

    async def user_names(self, user_ids: Collection[str]) -> dict[str, str]:
        """→ {用户 id: 姓名}（知识集维护人显示用）；查不到的不在结果里。"""
        found = await self._client.users(user_ids)
        return {uid: str(u.get("name") or u.get("account") or uid) for uid, u in found.items()}

    # ------------------------------------------------------------------ 数据权限（DataPermissions）

    @staticmethod
    def _tenant() -> str | None:
        """缓存键里的租户：跟着出站请求头去用户中心的那个。"""
        return IdentityRelay.outbound_headers().get(TENANT_HEADER)

    async def levels(self, user_id: str, dataset_ids: Collection[str]) -> dict[str, str]:
        tenant = self._tenant()

        async def load(missing: Sequence[_LevelKey]) -> dict[_LevelKey, str]:
            found = await self._client.levels(DATA_CODE, [d for _, _, d in missing], user_id)
            return {key: found[key[2]] for key in missing}

        found = await self._levels.get_many(
            [(tenant, user_id, d) for d in dataset_ids], self._levels_ttl, load
        )
        return {dataset: level for (_, _, dataset), level in found.items()}

    async def accessible(self, user_id: str, min_level: str = "READ") -> tuple[dict[str, str], str]:
        """有「全部知识库」授权的，逐个库不展开，只给编码级的级别。"""
        found = await self._accessible.get(
            (self._tenant(), user_id, min_level),
            self._levels_ttl,
            lambda: self._client.accessible_by(DATA_CODE, user_id, min_level=min_level),
        )
        return dict(found.items), found.type_level

    def _changed(self) -> None:
        """改完权限清掉本进程的缓存：不管成没成（超时的可能已经改了）。

        ★ 清在改之后：改之前清，清完到改完之间问回来的旧级别会再缓存一整个 TTL。
        """
        self._levels.clear()
        self._accessible.clear()

    async def create(self, dataset_id: str, name: str, grants: list[Grant]) -> None:
        try:
            await self._client.write(DATA_CODE, {dataset_id: grants}, names={dataset_id: name})
        finally:
            self._changed()

    async def acl(self, dataset_id: str) -> list[dict[str, Any]]:
        return (await self._client.acl(DATA_CODE, [dataset_id]))[dataset_id]

    async def grant(self, dataset_id: str, operator: str, grants: list[Grant]) -> None:
        try:
            await self._client.write(DATA_CODE, {dataset_id: grants}, operator=operator)
        finally:
            self._changed()

    async def update(
        self, acl_id: str, operator: str, *, level: str | None, include_sub: bool | None
    ) -> None:
        try:
            await self._client.update_grant(acl_id, operator, level=level, include_sub=include_sub)
        finally:
            self._changed()

    async def revoke(self, acl_id: str, operator: str) -> None:
        try:
            await self._client.revoke(acl_id, operator)
        finally:
            self._changed()

    async def rename(self, dataset_id: str, name: str) -> None:
        await self._client.rename(DATA_CODE, dataset_id, name)

    async def cleanup(self, dataset_id: str) -> None:
        try:
            await self._client.drop(DATA_CODE, [dataset_id])
        finally:
            self._changed()
