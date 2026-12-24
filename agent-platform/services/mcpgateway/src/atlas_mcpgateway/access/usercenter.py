"""UserCenterGateway：网关里唯一调用户中心的地方（防腐层，c4-model/mcpgateway/code-access.html）。

    数据权限    一页 Key、一个服务的全部工具各一次请求，不逐个调
                McpServer 一个服务一条（数据标识 = 服务名）：READ 授给 Key = 全部工具，
                OWNER 授给人 = 所有者；McpTool 一个工具一条（服务名/工具名）：READ = 只能用这个工具
    数字员工    每把 Key 在用户中心的权限主体
    用户        查人、选人
    授权快照    管理端的操作码、所属租户（按 auth-uid + 租户缓存）

★ 带上本次请求的身份请求头（access/identity.py）；数据面没有入站身份时用 Key 的主体；
  X-Caller-App 写 mcp-gateway。
★ 错误只有一套口径：
      不是 Owner、企业没开通            → Forbidden；去掉最后一个 Owner → Conflict
      没有这个人 / 这条数据              → NotFound（授权快照里是 Unauthorized）
      不可达、5xx、意外的 401 / 403     → Unavailable（503）—— 一律不放行
      其他                             → Invalid

两个实现：UserCenterGateway；测试里的内存实现（tests/gateway_testkit.py 的 FakePermissions）。
"""

from __future__ import annotations

from collections.abc import Collection, Iterable, Sequence
from dataclasses import dataclass
from typing import Any, Protocol
from uuid import UUID

import httpx
from atlas_ucclient import (
    AuthzSnapshot,
    Fault,
    Grant,
    Snapshots,
    UserCenterClient,
    UserCenterFault,
)

from ..db.models import DATA_SERVER, DATA_TOOL
from ..errors import Conflict, Forbidden, Invalid, NotFound, Unauthorized, Unavailable
from .identity import outbound_headers
from .key_access import KeyAccess

__all__ = [
    "DATA_SERVER",
    "DATA_TOOL",
    "AclEntry",
    "NewObject",
    "UserCenter",
    "UserCenterGateway",
    "key_access_from",
    "tool_data_id",
]


def tool_data_id(service: str, tool: str) -> str:
    return f"{service}/{tool}"


def key_access_from(servers: Iterable[str], tool_ids: Iterable[str]) -> KeyAccess:
    """用户中心给的数据标识 → KeyAccess（工具按服务分组）。"""
    grouped: dict[str, set[str]] = {}
    for data_id in tool_ids:
        service, sep, tool = data_id.partition("/")
        if sep and tool:
            grouped.setdefault(service, set()).add(tool)
    return KeyAccess(frozenset(servers), {s: frozenset(t) for s, t in grouped.items()})


@dataclass(frozen=True)
class AclEntry:
    """一条授权（用户中心的 ACL 行）。"""

    id: str
    level: str
    subject_type: str  # USER | DEPT
    subject_id: str
    subject_name: str = ""


@dataclass(frozen=True)
class NewObject:
    """要在用户中心登记的数据对象，连同它的第一批授权。"""

    data_id: str
    name: str
    owners: tuple[str, ...]
    readers: tuple[str, ...] = ()


class UserCenter(Protocol):
    # ── 判权
    async def key_access(self, subjects: Collection[str]) -> dict[str, KeyAccess]:
        """每个主体能用什么。用户中心里没有的主体不在结果里（没有任何权限）。

        只认授给单条数据的：编码级授权是给管理员的，不该落到 Key 上。"""
        ...

    async def owned(self, user: str) -> tuple[frozenset[str], bool]:
        """这个人是所有者的服务（单独授给他的）；第二项 = 有「全部 MCP 服务 · 所有者」。"""
        ...

    async def authz(self, uid: str, tenant: UUID) -> AuthzSnapshot:
        """不在这个租户里、停用、不存在 → Unauthorized。"""
        ...

    # ── 数据对象与授权
    async def register(self, data_code: str, objects: Sequence[NewObject]) -> None:
        """登记数据对象并写第一批授权（不需要操作人）。有一条已经有授权就都不写，Conflict。"""
        ...

    async def rename(self, data_code: str, data_id: str, name: str) -> None: ...

    async def drop(self, data_code: str, data_ids: Collection[str]) -> None:
        """删掉这些数据对象和它们的全部授权（没有的跳过）。"""
        ...

    async def acl(self, data_code: str, data_ids: Collection[str]) -> dict[str, list[AclEntry]]:
        """每条数据的授权；没登记的是空列表。"""
        ...

    async def grant(
        self,
        data_code: str,
        data_ids: Collection[str],
        operator: str,
        *,
        level: str,
        users: Sequence[str],
    ) -> None:
        """在这些数据上给用户（含 Key 主体）授权。操作人要是每条数据的 Owner（用户中心校验）。"""
        ...

    async def revoke(self, acl_ids: Collection[str], operator: str) -> None:
        """收回这些授权（可以落在不同的数据上）；已经不在的跳过。"""
        ...

    # ── 用户与主体
    async def user(self, uid: str) -> dict[str, Any] | None: ...

    async def search_users(self, q: str) -> list[dict[str, Any]]:
        """选人（只有人，不含数字员工）：添加所有者时用。"""
        ...

    async def user_by_account(self, account: str) -> dict[str, Any] | None: ...

    async def create_subject(self, *, ref: str, name: str, owner: str) -> str:
        """为一把 Key 建用户中心主体（幂等：同一个 ref 返回同一个 uid）。→ uid。"""
        ...

    async def set_subject_active(self, uid: str, active: bool) -> None: ...


def _acl_entry(row: dict[str, Any]) -> AclEntry:
    subject = row["subject"]
    return AclEntry(
        id=str(row["id"]),
        level=str(row["permission"]),
        subject_type=str(subject["type"]),
        subject_id=str(subject["id"]),
        subject_name=str(subject.get("name") or ""),
    )


_ERRORS = {
    Fault.APP_NOT_ENABLED: Forbidden,
    Fault.NOT_OWNER: Forbidden,
    Fault.LAST_OWNER: Conflict,
    Fault.NOT_FOUND: NotFound,
}


def _error(fault: UserCenterFault) -> Exception:
    if fault.kind is Fault.UNAVAILABLE:
        return Unavailable(fault.message, code="AUTHZ_UNAVAILABLE")
    return _ERRORS.get(fault.kind, Invalid)(fault.message, code=fault.code or None)


class UserCenterGateway:
    def __init__(
        self,
        base_url: str,
        *,
        snapshot_ttl_s: float = 30.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._client = UserCenterClient(
            base_url,
            app_name="MCP 网关",
            identity=outbound_headers,
            to_error=_error,
            transport=transport,
        )
        self._snapshots = Snapshots(snapshot_ttl_s)

    async def aclose(self) -> None:
        await self._client.aclose()

    # ------------------------------------------------------------------ 判权

    async def key_access(self, subjects: Collection[str]) -> dict[str, KeyAccess]:
        found = await self._client.accessible((DATA_SERVER, DATA_TOOL), subjects)
        return {
            uid: key_access_from(codes[DATA_SERVER].items, codes[DATA_TOOL].items)
            for uid, codes in found.items()
        }

    async def owned(self, user: str) -> tuple[frozenset[str], bool]:
        mine = await self._client.accessible_by(DATA_SERVER, user, min_level="OWNER")
        return frozenset(mine.items), mine.type_level == "OWNER"

    async def authz(self, uid: str, tenant: UUID) -> AuthzSnapshot:
        try:
            snap = await self._snapshots.of(self._client, uid, tenant)
        except NotFound as exc:
            raise Unauthorized("请先登录") from exc
        if snap.disabled:
            raise Unauthorized("账号已停用")
        return snap

    # ------------------------------------------------------------------ 数据对象与授权

    async def register(self, data_code: str, objects: Sequence[NewObject]) -> None:
        try:
            await self._client.write(
                data_code,
                {
                    o.data_id: [
                        *(Grant.user("OWNER", u) for u in o.owners),
                        *(Grant.user("READ", u) for u in o.readers),
                    ]
                    for o in objects
                },
                names={o.data_id: o.name or o.data_id for o in objects},
            )
        except Forbidden as exc:
            if exc.code != "OWNER_REQUIRED":
                raise
            # 有数据已经有授权
            raise Conflict(
                f"用户中心里已经登记过 {data_code} {'、'.join(o.data_id for o in objects)}",
                code="UC_REGISTERED",
            ) from exc

    async def rename(self, data_code: str, data_id: str, name: str) -> None:
        await self._client.rename(data_code, data_id, name)

    async def drop(self, data_code: str, data_ids: Collection[str]) -> None:
        await self._client.drop(data_code, data_ids)

    async def acl(self, data_code: str, data_ids: Collection[str]) -> dict[str, list[AclEntry]]:
        found = await self._client.acl(data_code, data_ids)
        return {i: [_acl_entry(row) for row in rows] for i, rows in found.items()}

    async def grant(
        self,
        data_code: str,
        data_ids: Collection[str],
        operator: str,
        *,
        level: str,
        users: Sequence[str],
    ) -> None:
        if users:
            grants = [Grant.user(level, u) for u in users]
            await self._client.write(data_code, dict.fromkeys(data_ids, grants), operator=operator)

    async def revoke(self, acl_ids: Collection[str], operator: str) -> None:
        await self._client.revoke_many(acl_ids, operator)

    # ------------------------------------------------------------------ 用户与主体

    async def user(self, uid: str) -> dict[str, Any] | None:
        return await self._client.user(uid)

    async def search_users(self, q: str) -> list[dict[str, Any]]:
        return await self._client.search_users(q)

    async def user_by_account(self, account: str) -> dict[str, Any] | None:
        return await self._client.user_by_account(account)

    async def create_subject(self, *, ref: str, name: str, owner: str) -> str:
        created = await self._client.create_digital_employee(
            external_ref=ref,
            name=name[:32],
            owner=owner,
            description="MCP 网关的 API Key（授权授给它）",
        )
        return str(created["id"])

    async def set_subject_active(self, uid: str, active: bool) -> None:
        try:
            await self._client.set_digital_employee_enabled(uid, active)
        except NotFound:
            return
