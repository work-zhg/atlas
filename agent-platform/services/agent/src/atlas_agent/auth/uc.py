"""用户中心开放接口客户端（/open/v1）。Atlas 与用户中心的唯一接触点（权限设计 §4、§5）。

★ 内网免令牌（内网身份传递 §3、§11）：应用身份 = 请求头 X-Caller-App: atlas；租户与「谁在用」
  原样透传本次调用的 X-Tenant-Id / X-Uid（outbound.py）。用户中心按它们建立租户上下文。
★ 测试里用内存实现替换，业务代码只依赖这里的方法签名。
★ 数据权限、整类授权一律走批量接口（…/batch）：批量的是唯一实现，单条的是它的特例。
"""

from __future__ import annotations

from collections.abc import Collection, Iterator, Mapping, Sequence
from typing import Any
from uuid import UUID

import httpx

from ..config import Settings
from ..errors import AppError
from ..outbound import outbound_headers

__all__ = ["UCClient", "UCError"]

#: 用户中心批量接口一次最多收多少个 id
BATCH_MAX = 500


def _batches(items: Collection[str]) -> Iterator[list[str]]:
    rows = list(dict.fromkeys(items))
    for i in range(0, len(rows), BATCH_MAX):
        yield rows[i : i + BATCH_MAX]


class UCError(AppError):
    """用户中心返回的业务错误，或用户中心不可用。"""

    status_code = 502

    def __init__(self, kind: str, message: str, status_code: int = 502) -> None:
        super().__init__(message)
        self.kind = kind
        self.message = message
        self.status_code = status_code


class UCClient:
    def __init__(
        self, settings: Settings, transport: httpx.AsyncBaseTransport | None = None
    ) -> None:
        self.settings = settings
        # 用户中心在内网 / 本机：不走代理
        self._http = httpx.AsyncClient(
            base_url=settings.uc_base_url, timeout=10.0, transport=transport, trust_env=False
        )

    async def aclose(self) -> None:
        await self._http.aclose()

    async def _call(self, method: str, path: str, **kw: Any) -> Any:
        try:
            r = await self._http.request(method, path, headers=outbound_headers(), **kw)
        except httpx.HTTPError as exc:
            raise UCError("uc_unavailable", "用户中心暂不可用，请稍后重试", 503) from exc
        if r.status_code >= 400:
            try:
                body = r.json()
            except ValueError:
                raise UCError("uc_error", f"用户中心返回 {r.status_code}") from None
            status = r.status_code if r.status_code in (401, 403, 404, 409, 422) else 502
            raise UCError(
                str(body.get("code", "uc_error")).lower(),
                str(body.get("message", "用户中心返回错误")),
                status,
            )
        return r.json()

    async def authz(self, user_id: UUID) -> dict[str, Any]:
        """授权快照：{can_access, roles, permissions, menus}（不在应用可访问范围时全空）。"""
        return await self._call("GET", f"/open/v1/users/{user_id}/authz")

    async def data_type_levels(self, user_id: UUID, data_codes: Sequence[str]) -> dict[str, str]:
        """数据编码级授权 → {编码: 用户对该编码下全部数据的级别}；没登记的编码是 NONE。"""
        r = await self._call(
            "POST",
            "/open/v1/data-permissions/type/batch",
            json={"data_codes": list(data_codes), "user_id": str(user_id)},
        )
        return dict(r["levels"])

    async def user(self, user_id: UUID) -> dict[str, Any]:
        return await self._call("GET", f"/open/v1/users/{user_id}")

    async def search_users(
        self, q: str | None, *, size: int = 20, digital: bool = False
    ) -> list[dict[str, Any]]:
        """选人：本应用可访问范围内、未停用的用户 → [{id, user_type, account, name, dept_id}]。

        digital=True 连数字员工一起（共享知识库给 Agent 时要能选到它）。
        """
        params: dict[str, Any] = {"q": q or "", "size": size}
        if digital:
            params["types"] = "human,digital"
        r = await self._call("GET", "/open/v1/users", params=params)
        return list(r["items"])

    async def depts_tree(self) -> list[dict[str, Any]]:
        """→ [{id, parent_id, name, leader_id}]（全部部门，按层级排序）"""
        return await self._call("GET", "/open/v1/depts/tree")

    # ───────────────────────────── 数字员工（数字员工设计 §4）

    async def create_digital_employee(
        self, *, external_ref: str, name: str, owner_id: UUID, description: str | None = None
    ) -> dict[str, Any]:
        """幂等：同一 external_ref（agent id）重复调用返回同一个 → {id, account, name, status…}"""
        return await self._call(
            "POST",
            "/open/v1/digital-employees",
            json={
                "external_ref": external_ref,
                "name": name,
                "owner_id": str(owner_id),
                "description": description,
            },
        )

    async def digital_employee(self, uid: UUID) -> dict[str, Any]:
        return await self._call("GET", f"/open/v1/digital-employees/{uid}")

    async def update_digital_employee(self, uid: UUID, **fields: Any) -> dict[str, Any]:
        body = {k: (str(v) if isinstance(v, UUID) else v) for k, v in fields.items()}
        return await self._call("PATCH", f"/open/v1/digital-employees/{uid}", json=body)

    async def set_digital_employee_enabled(self, uid: UUID, enabled: bool) -> dict[str, Any]:
        action = "enable" if enabled else "disable"
        return await self._call("POST", f"/open/v1/digital-employees/{uid}/{action}")

    # ───────────────────────────── 数据权限（AtlasAgent 等，权限设计 §7.2）

    async def data_checks(
        self, data_code: str, data_ids: Collection[str], user_id: UUID
    ) -> dict[str, str]:
        """→ {数据 id: 用户的有效级别}（含编码级授权）：NONE | READ | WRITE | OWNER"""
        out: dict[str, str] = {}
        for ids in _batches(data_ids):
            r = await self._call(
                "POST",
                "/open/v1/data-permissions/check/batch",
                json={"data_code": data_code, "data_ids": ids, "user_id": str(user_id)},
            )
            out.update(r["levels"])
        return out

    async def data_check(self, data_code: str, data_id: str, user_id: UUID) -> str:
        return (await self.data_checks(data_code, [data_id], user_id))[data_id]

    async def data_accessible(
        self, data_code: str, user_id: UUID, *, min_level: str = "READ"
    ) -> tuple[dict[str, str], str]:
        """→ ({data_id: 单条授权的级别}, 编码级授权给的级别)。一次取全。"""
        r = await self._call(
            "POST",
            "/open/v1/data-permissions/accessible/batch",
            json={"data_codes": [data_code], "user_ids": [str(user_id)], "min": min_level},
        )
        mine = r["users"].get(str(user_id))
        if mine is None:  # 用户中心里没有这个人
            return {}, "NONE"
        granted = mine[data_code]
        return dict(granted["items"]), str(granted["type_permission"])

    async def data_grant(
        self,
        data_code: str,
        data_id: str,
        grants: list[dict[str, Any]],
        *,
        data_name: str | None = None,
        operator_id: UUID | None = None,
    ) -> Any:
        """批量写授权：首写（数据还没登记）必须含一名 OWNER；之后要 operator_id 是 Owner。

        grants：[{permission, subject_type: USER|DEPT, subject_id, include_sub}]
        """
        body: dict[str, Any] = {"data_code": data_code, "data_id": data_id, "grants": grants}
        if data_name is not None:
            body["data_name"] = data_name
        if operator_id is not None:
            body["operator_id"] = str(operator_id)
        return await self._call("POST", "/open/v1/data-permissions/batch", json=body)

    async def data_grant_many(
        self,
        data_code: str,
        grants: Mapping[str, list[dict[str, Any]]],
        *,
        names: Mapping[str, str] | None = None,
        operator_id: UUID | None = None,
    ) -> None:
        """给多条数据写授权：{data_id: 授权}，规则同 data_grant。一次请求一个事务。"""
        for ids in _batches(grants):
            body: dict[str, Any] = {
                "data_code": data_code,
                "objects": [
                    {"data_id": i, "data_name": (names or {}).get(i), "grants": grants[i]}
                    for i in ids
                ],
            }
            if operator_id is not None:
                body["operator_id"] = str(operator_id)
            await self._call("POST", "/open/v1/data-permissions/objects/batch", json=body)

    async def data_acls(
        self, data_code: str, data_ids: Collection[str]
    ) -> dict[str, list[dict[str, Any]]]:
        """→ {数据 id: 授权明细}；还没登记的是 []"""
        out: dict[str, list[dict[str, Any]]] = {}
        for ids in _batches(data_ids):
            r = await self._call(
                "POST",
                "/open/v1/data-permissions/acl/batch",
                json={"data_code": data_code, "data_ids": ids},
            )
            out.update(r["items"])
        return out

    async def data_acl(self, data_code: str, data_id: str) -> list[dict[str, Any]]:
        return (await self.data_acls(data_code, [data_id]))[data_id]

    async def data_acl_update(
        self, acl_id: str, operator_id: UUID, *, level: str | None, include_sub: bool | None
    ) -> None:
        body: dict[str, Any] = {"operator_id": str(operator_id)}
        if level is not None:
            body["permission"] = level
        if include_sub is not None:
            body["include_sub"] = include_sub
        await self._call("PATCH", f"/open/v1/data-permissions/acl/{acl_id}", json=body)

    async def data_acl_delete(self, acl_id: str, operator_id: UUID) -> None:
        await self._call(
            "DELETE",
            f"/open/v1/data-permissions/acl/{acl_id}",
            params={"operator_id": str(operator_id)},
        )

    async def data_rename(self, data_code: str, data_id: str, data_name: str) -> None:
        try:
            await self._call(
                "PATCH",
                "/open/v1/data-objects",
                json={"data_code": data_code, "data_id": data_id, "data_name": data_name},
            )
        except UCError as exc:
            if exc.status_code != 404:  # 还没登记：无事可做
                raise
