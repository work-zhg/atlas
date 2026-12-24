"""本服务里唯一调用户中心的地方。

访问控制（授权快照、团队级别）和团队（成员与级别的读写）各自包一层，业务代码只依赖那两层。

★ 内网免令牌：应用身份 = 请求头 X-Caller-App: teamflow（决定数据编码属于哪个应用）；X-Uid、
  X-Tenant-Id 透传本次调用的身份（决定租户），见 outbound.py。
★ 要几个就一次问几个：不要在循环里逐个调。
★ 测试里用内存实现替换（tests/fakes.py），方法签名一致。
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any
from uuid import UUID

import httpx
from atlas_ucclient import AuthzSnapshot, Fault, Grant, UserCenterClient, UserCenterFault

from .errors import Conflict, Forbidden, Invalid, NotFound, Upstream
from .outbound import outbound_headers

__all__ = ["MARKET_CODE", "TEAM_CODE", "UserCenter"]

#: 团队的数据编码：单条授权 = 某个团队的级别；编码级授权 = 「全部团队」
TEAM_CODE = "Team"
#: 流程市场的数据编码：只看编码级授权（系统租户里有读写的人能维护市场）
MARKET_CODE = "FlowMarket"

_ERRORS = {
    Fault.APP_NOT_ENABLED: Forbidden,
    Fault.NOT_OWNER: Forbidden,
    Fault.LAST_OWNER: Conflict,
    Fault.CONFLICT: Conflict,
    Fault.NOT_FOUND: NotFound,
}


def _error(fault: UserCenterFault) -> Exception:
    if fault.kind is Fault.UNAVAILABLE:
        return Upstream("UC_UNAVAILABLE", fault.message)
    return _ERRORS.get(fault.kind, Invalid)(
        fault.code or "UC_ERROR", fault.message, **fault.details
    )


class UserCenter:
    def __init__(self, base_url: str, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._client = UserCenterClient(
            base_url,
            app_name="AI TeamFlow",
            identity=outbound_headers,
            to_error=_error,
            transport=transport,
        )

    async def aclose(self) -> None:
        await self._client.aclose()

    # ───────────────────────────── 人、租户、授权快照

    async def authz(self, uid: UUID) -> AuthzSnapshot:
        return await self._client.authz(uid)

    async def users_by_id(self, uids: Sequence[UUID]) -> list[dict[str, Any]]:
        """一批人的资料：[{id, name, account, status, …}]；查不到的不在结果里。"""
        return list((await self._client.users([str(u) for u in uids])).values())

    async def search_users(self, q: str | None, *, size: int = 20) -> list[dict[str, Any]]:
        return await self._client.search_users(q, size=size)

    async def tenants(self) -> list[dict[str, Any]]:
        """开通了 TeamFlow 的租户：[{id, code, name, status, is_system}]。"""
        return await self._client.tenants()

    # ───────────────────────────── 数据权限

    async def data_level(self, code: str, data_id: UUID, uid: UUID) -> str:
        """单条数据的有效级别（已含编码级授权）。"""
        return (await self._client.levels(code, [str(data_id)], uid))[str(data_id)]

    async def type_levels(self, codes: Sequence[str], uid: UUID) -> dict[str, str]:
        """对几个编码下全部数据的级别（编码级授权）：{编码: 级别}，没登记的编码是 NONE。"""
        return await self._client.type_levels(codes, uid)

    async def accessible(self, code: str, uid: UUID, min_level: str = "READ") -> dict[str, str]:
        """有单条授权的全部数据 → {data_id: 级别}（不含编码级授权）。"""
        return dict((await self._client.accessible_by(code, uid, min_level=min_level)).items)

    async def write_grants(
        self, code: str, data_id: UUID, data_name: str, grants: list[Grant], operator: UUID | None
    ) -> None:
        """数据还没有任何授权时（新建）可以不带 operator，但要有一条 OWNER；之后必须带 operator，
        且他是 Owner —— 用户中心兜底。
        """
        key = str(data_id)
        await self._client.write(code, {key: grants}, names={key: data_name}, operator=operator)

    async def acl(self, code: str, data_id: UUID) -> list[dict[str, Any]]:
        return (await self._client.acl(code, [str(data_id)]))[str(data_id)]

    async def holders(
        self, code: str, data_id: UUID, min_level: str = "READ"
    ) -> list[dict[str, Any]]:
        """展开到人的持有人：[{user: {id, name, account}, permission}]。"""
        return await self._client.holders(code, str(data_id), min_level=min_level)

    async def update_grant(self, acl_id: str, operator: UUID, *, permission: str) -> None:
        await self._client.update_grant(acl_id, operator, level=permission)

    async def delete_grant(self, acl_id: str, operator: UUID) -> None:
        await self._client.revoke(acl_id, operator)

    async def delete_data(self, code: str, data_id: UUID) -> None:
        """删一条数据的全部授权（删租户时清团队的授权）。"""
        await self._client.drop(code, [str(data_id)])

    async def rename_data(self, code: str, data_id: UUID, name: str) -> None:
        await self._client.rename(code, str(data_id), name)
