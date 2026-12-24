"""Agent 服务里唯一调用户中心的地方（权限设计 §4、§5）。

★ 内网免令牌（内网身份传递 §3、§11）：应用身份 = 请求头 X-Caller-App: atlas；租户与「谁在用」
  原样透传本次调用的 X-Tenant-Id / X-Uid（outbound.py）。用户中心按它们建立租户上下文。
★ 测试里用内存实现替换，业务代码只依赖这里的方法签名。
"""

from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence
from typing import Any
from uuid import UUID

import httpx
from atlas_ucclient import AuthzSnapshot, Fault, Grant, UserCenterClient, UserCenterFault

from ..config import Settings
from ..errors import AppError
from ..outbound import outbound_headers

__all__ = ["UCClient", "UCError"]


class UCError(AppError):
    """用户中心返回的业务错误，或用户中心不可用。"""

    status_code = 502

    def __init__(self, kind: str, message: str, status_code: int = 502) -> None:
        super().__init__(message)
        self.kind, self.code = kind, kind.upper()
        self.status_code = status_code


_STATUS = {
    Fault.UNAVAILABLE: 503,
    Fault.APP_NOT_ENABLED: 403,
    Fault.NOT_OWNER: 403,
    Fault.NOT_FOUND: 404,
    Fault.LAST_OWNER: 409,
    Fault.CONFLICT: 409,
    Fault.INVALID: 422,
}


def _error(fault: UserCenterFault) -> Exception:
    code = "uc_unavailable" if fault.kind is Fault.UNAVAILABLE else fault.code or "uc_error"
    return UCError(code.lower(), fault.message, _STATUS[fault.kind])


class UCClient:
    def __init__(
        self, settings: Settings, transport: httpx.AsyncBaseTransport | None = None
    ) -> None:
        self.settings = settings
        self._client = UserCenterClient(
            settings.uc_base_url,
            app_name="Agent 平台",
            identity=outbound_headers,
            to_error=_error,
            transport=transport,
        )

    async def aclose(self) -> None:
        await self._client.aclose()

    async def authz(self, user_id: UUID) -> AuthzSnapshot:
        """授权快照（不在应用可访问范围时 can_access 为假，别的全空）。"""
        return await self._client.authz(user_id)

    async def data_type_levels(self, user_id: UUID, data_codes: Sequence[str]) -> dict[str, str]:
        """数据编码级授权 → {编码: 用户对该编码下全部数据的级别}；没登记的编码是 NONE。"""
        return await self._client.type_levels(data_codes, user_id)

    async def user(self, user_id: UUID) -> dict[str, Any] | None:
        """资料；用户中心里没有这个人 → None。"""
        return await self._client.user(user_id)

    async def search_users(
        self, q: str | None, *, size: int = 20, digital: bool = False
    ) -> list[dict[str, Any]]:
        """选人：本应用可访问范围内、未停用的用户 → [{id, user_type, account, name, dept_id}]。

        digital=True 连数字员工一起（共享知识库给 Agent 时要能选到它）。
        """
        types = "human,digital" if digital else "human"
        return await self._client.search_users(q, size=size, types=types)

    async def depts_tree(self) -> list[dict[str, Any]]:
        """→ [{id, parent_id, name, leader_id}]（全部部门，按层级排序）"""
        return await self._client.depts()

    # ───────────────────────────── 数字员工（数字员工设计 §4）

    async def create_digital_employee(
        self, *, external_ref: str, name: str, owner_id: UUID, description: str | None = None
    ) -> dict[str, Any]:
        """幂等：同一 external_ref（agent id）重复调用返回同一个 → {id, account, name, status…}"""
        return await self._client.create_digital_employee(
            external_ref=external_ref, name=name, owner=owner_id, description=description
        )

    async def digital_employee(self, uid: UUID) -> dict[str, Any]:
        return await self._client.digital_employee(uid)

    async def update_digital_employee(self, uid: UUID, **fields: Any) -> dict[str, Any]:
        return await self._client.update_digital_employee(uid, **fields)

    async def set_digital_employee_enabled(self, uid: UUID, enabled: bool) -> dict[str, Any]:
        return await self._client.set_digital_employee_enabled(uid, enabled)

    # ───────────────────────────── 数据权限（AtlasAgent 等，权限设计 §7.2）

    async def data_checks(
        self, data_code: str, data_ids: Collection[str], user_id: UUID
    ) -> dict[str, str]:
        """→ {数据 id: 用户的有效级别}（含编码级授权）：NONE | READ | WRITE | OWNER"""
        return await self._client.levels(data_code, data_ids, user_id)

    async def data_check(self, data_code: str, data_id: str, user_id: UUID) -> str:
        return (await self.data_checks(data_code, [data_id], user_id))[data_id]

    async def data_accessible(
        self, data_code: str, user_id: UUID, *, min_level: str = "READ"
    ) -> tuple[dict[str, str], str]:
        """→ ({data_id: 单条授权的级别}, 编码级授权给的级别)。一次取全。"""
        found = await self._client.accessible_by(data_code, user_id, min_level=min_level)
        return dict(found.items), found.type_level

    async def data_grant(
        self,
        data_code: str,
        data_id: str,
        grants: list[Grant],
        *,
        data_name: str | None = None,
        operator_id: UUID | None = None,
    ) -> None:
        """给一条数据写授权：首写（数据还没登记）必须含一名 OWNER；之后要 operator_id 是 Owner。"""
        names = None if data_name is None else {data_id: data_name}
        await self.data_grant_many(
            data_code, {data_id: grants}, names=names, operator_id=operator_id
        )

    async def data_grant_many(
        self,
        data_code: str,
        grants: Mapping[str, list[Grant]],
        *,
        names: Mapping[str, str] | None = None,
        operator_id: UUID | None = None,
    ) -> None:
        """给多条数据写授权：{data_id: 授权}，规则同 data_grant。一次请求一个事务。"""
        await self._client.write(data_code, grants, names=names, operator=operator_id)

    async def data_acls(
        self, data_code: str, data_ids: Collection[str]
    ) -> dict[str, list[dict[str, Any]]]:
        """→ {数据 id: 授权明细}；还没登记的是 []"""
        return await self._client.acl(data_code, data_ids)

    async def data_acl(self, data_code: str, data_id: str) -> list[dict[str, Any]]:
        return (await self.data_acls(data_code, [data_id]))[data_id]

    async def data_acl_update(
        self, acl_id: str, operator_id: UUID, *, level: str | None, include_sub: bool | None
    ) -> None:
        await self._client.update_grant(acl_id, operator_id, level=level, include_sub=include_sub)

    async def data_acl_delete(self, acl_id: str, operator_id: UUID) -> None:
        await self._client.revoke(acl_id, operator_id)

    async def data_rename(self, data_code: str, data_id: str, data_name: str) -> None:
        await self._client.rename(data_code, data_id, data_name)
