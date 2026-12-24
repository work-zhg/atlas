"""用户中心开放接口的客户端。

★ 内网免令牌：X-Caller-App 说明是哪个应用在调（决定数据编码属于谁），X-Tenant-Id 决定在哪个企业里
  查，X-Uid 说明谁在操作。由 identity 每次现取，或者用 acting 换一组。
★ 要几个就一次问几个：批量接口一次最多 500 个，更多的在这里分批。单个的就是只有一个的批。
★ 失败先归成 UserCenterFault，再经 to_error 换成服务自己的错误类型：业务代码不认识这个库的异常。
"""

from __future__ import annotations

import copy
import logging
from collections.abc import Callable, Collection, Iterator, Mapping, Sequence
from typing import Any, Final, Self
from uuid import UUID

import httpx
from atlas_servicekit import internal_client

from .faults import Fault, UserCenterFault, classify
from .models import (
    Accessible,
    AuthzSnapshot,
    DeptInfo,
    DigitalEmployeeInfo,
    Grant,
    GrantInfo,
    HolderInfo,
    Level,
    TenantInfo,
    UserDetail,
    UserInfo,
)

__all__ = ["UserCenterClient", "identity_headers"]

logger = logging.getLogger(__name__)

#: 批量接口一次最多收多少个
BATCH_MAX = 500
#: 显示名在用户中心里最长多少个字
NAME_MAX = 100
_USERS_PAGE = 200
_TENANT_HEADER = "X-Tenant-Id"
_RAISE: Final = object()


def identity_headers(app_code: str, tenant: UUID, uid: str | UUID | None = None) -> dict[str, str]:
    """以哪个应用的身份、在哪个企业里、谁在操作。"""
    headers = {"X-Caller-App": app_code, _TENANT_HEADER: str(tenant)}
    if uid:
        headers["X-Uid"] = str(uid)
    return headers


class UserCenterClient:
    def __init__(
        self,
        base_url: str | Callable[[], str],
        *,
        app_name: str,
        identity: Callable[[], Mapping[str, str]] = dict,
        to_error: Callable[[UserCenterFault], Exception] = lambda fault: fault,
        timeout: float = 10.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        """base_url 可以是函数：每次现取，系统参数改了不用重启。
        app_name：本应用显示给人看的名字，企业没开通时要告诉他是哪个。
        transport：测试里换成假的用户中心。"""
        self._base_url = base_url if callable(base_url) else lambda: base_url
        self._app_name = app_name
        self._identity = identity
        self._to_error = to_error
        self._http = internal_client("usercenter", timeout=timeout, transport=transport)

    async def aclose(self) -> None:
        await self._http.aclose()

    def acting(self, headers: Mapping[str, str]) -> Self:
        """换一组身份的同一个客户端（连接池共用）。"""
        other = copy.copy(self)
        other._identity = lambda: headers
        return other

    async def _call(
        self,
        method: str,
        path: str,
        *,
        missing: Any = _RAISE,
        tenant: UUID | None = None,
        not_found: Collection[int] = (404,),
        **kw: Any,
    ) -> Any:
        """missing：用户中心回「没有」时当作什么结果；不给就报错。"""
        headers = dict(self._identity())
        if tenant is not None:
            headers[_TENANT_HEADER] = str(tenant)
        url = f"{self._base_url().rstrip('/')}/open/v1{path}"
        try:
            r = await self._http.request(method, url, headers=headers, **kw)
        except httpx.HTTPError as exc:
            logger.warning("用户中心不可达：%s %s：%s", method, path, exc)
            fault = UserCenterFault(Fault.UNAVAILABLE, "用户中心暂不可用，请稍后重试")
            raise self._to_error(fault) from exc
        if r.status_code < 400:
            return r.json() if r.content else None
        fault = self._fault(r, not_found)
        if fault.kind is Fault.NOT_FOUND and missing is not _RAISE:
            return missing
        if fault.kind is Fault.UNAVAILABLE:
            logger.warning(
                "用户中心没有正常回答 %s %s：%s %s", method, path, r.status_code, r.text[:200]
            )
        raise self._to_error(fault)

    def _fault(self, r: httpx.Response, not_found: Collection[int]) -> UserCenterFault:
        try:
            body = r.json()
        except ValueError:
            body = None
        if not isinstance(body, dict):
            body = {}
        code = str(body.get("code") or "")
        kind = classify(r.status_code, code)
        if r.status_code in not_found and kind in (Fault.UNAVAILABLE, Fault.INVALID):
            kind = Fault.NOT_FOUND
        message = {
            Fault.UNAVAILABLE: "用户中心暂不可用，请稍后重试",
            Fault.APP_NOT_ENABLED: f"这个企业没有开通「{self._app_name}」",
        }.get(kind) or str(body.get("message") or "用户中心拒绝了请求")
        details = body.get("details")
        return UserCenterFault(
            kind,
            message,
            code=code,
            status=r.status_code,
            details=details if isinstance(details, dict) else None,
        )

    # ───────────────────────────── 授权快照

    async def authz(self, uid: str | UUID, tenant: UUID | None = None) -> AuthzSnapshot:
        """tenant：在哪个企业里查，不给就用身份头里的。没有这个人、不在这个企业里 → NOT_FOUND。"""
        body = await self._call(
            "GET", f"/users/{uid}/authz", tenant=tenant, not_found=(401, 404, 422)
        )
        return AuthzSnapshot.of(body)

    # ───────────────────────────── 人、部门、企业

    async def user(self, uid: str | UUID) -> UserDetail | None:
        """资料（含已停用的），带部门路径、直属上级。"""
        return await self._call("GET", f"/users/{uid}", missing=None, not_found=(404, 422))

    async def user_by_account(self, account: str) -> UserDetail | None:
        return await self._call("GET", f"/users/by-account/{account}", missing=None)

    async def users(self, uids: Collection[str]) -> dict[str, UserInfo]:
        """{用户 id: 基本资料}（含已停用的、数字员工）；查不到的不在结果里。

        不是 uuid 的（历史数据、system）用户中心里不会有，混在一批里会让整批被拒：先去掉。
        """
        wanted = [u for u in dict.fromkeys(uids) if _is_uuid(u)]
        out: dict[str, UserInfo] = {}
        for ids in _batches(wanted):
            rows = await self._call("POST", "/users/batch", json={"ids": ids})
            out |= {str(u["id"]): u for u in rows or ()}
        return out

    async def search_users(
        self, q: str | None, *, size: int = 20, types: str = "human"
    ) -> list[UserInfo]:
        """选人：本应用可访问范围内、没停用的。types=human,digital 连数字员工一起。"""
        params = {"q": q or "", "size": size, "types": types}
        return list((await self._call("GET", "/users", params=params))["items"])

    async def all_users(self, *, types: str = "human") -> list[UserInfo]:
        """本应用可访问范围内没停用的全部人。"""
        out: list[UserInfo] = []
        page = 1
        while True:
            params = {"types": types, "page": page, "size": _USERS_PAGE}
            body = await self._call("GET", "/users", params=params)
            items = body.get("items") or []
            out.extend(items)
            if not items or len(out) >= int(body.get("total") or 0):
                return out
            page += 1

    async def depts(self) -> list[DeptInfo]:
        """全部部门，按层级排序。"""
        return list(await self._call("GET", "/depts/tree") or ())

    async def tenants(self) -> list[TenantInfo]:
        """开通了本应用的企业。"""
        return list(await self._call("GET", "/tenants") or ())

    # ───────────────────────────── 数字员工

    async def create_digital_employee(
        self, *, external_ref: str, name: str, owner: str | UUID, description: str | None = None
    ) -> DigitalEmployeeInfo:
        """同一个 external_ref 重复调用返回同一个。"""
        body = {
            "external_ref": external_ref,
            "name": name,
            "owner_id": str(owner),
            "description": description,
        }
        created: DigitalEmployeeInfo = await self._call("POST", "/digital-employees", json=body)
        return created

    async def digital_employee(self, uid: str | UUID) -> DigitalEmployeeInfo:
        found: DigitalEmployeeInfo = await self._call("GET", f"/digital-employees/{uid}")
        return found

    async def update_digital_employee(self, uid: str | UUID, **fields: Any) -> DigitalEmployeeInfo:
        body = {k: str(v) if isinstance(v, UUID) else v for k, v in fields.items()}
        row: DigitalEmployeeInfo = await self._call("PATCH", f"/digital-employees/{uid}", json=body)
        return row

    async def set_digital_employee_enabled(
        self, uid: str | UUID, enabled: bool
    ) -> DigitalEmployeeInfo:
        action = "enable" if enabled else "disable"
        row: DigitalEmployeeInfo = await self._call("POST", f"/digital-employees/{uid}/{action}")
        return row

    # ───────────────────────────── 数据权限：查

    async def levels(
        self, data_code: str, data_ids: Collection[str], uid: str | UUID
    ) -> dict[str, str]:
        """{数据 id: 这个人的有效级别}（已含「全部」级别）。没有这个人：都是 NONE。"""
        out: dict[str, str] = {}
        for ids in _batches(dict.fromkeys(data_ids)):
            body = await self._call(
                "POST",
                "/data-permissions/check/batch",
                missing={"levels": {}},
                json={"data_code": data_code, "data_ids": ids, "user_id": str(uid)},
            )
            out |= {i: str(body["levels"].get(i) or Level.NONE.name) for i in ids}
        return out

    async def accessible(
        self, data_codes: Sequence[str], uids: Collection[str], *, min_level: str = "READ"
    ) -> dict[str, dict[str, Accessible]]:
        """{用户: {编码: 能访问什么}}。没有的人不在结果里；编码还没登记：谁都没有。"""
        out: dict[str, dict[str, Accessible]] = {}
        for ids in _batches(dict.fromkeys(uids)):
            body = await self._call(
                "POST",
                "/data-permissions/accessible/batch",
                missing={"users": {}},
                json={"data_codes": list(data_codes), "user_ids": ids, "min": min_level},
            )
            for uid, by_code in body["users"].items():
                out[uid] = {
                    code: Accessible(dict(row["items"]), str(row["type_permission"]))
                    for code, row in by_code.items()
                }
        return out

    async def accessible_by(
        self, data_code: str, uid: str | UUID, *, min_level: str = "READ"
    ) -> Accessible:
        """一个人在一个编码下能访问什么。"""
        found = await self.accessible([data_code], [str(uid)], min_level=min_level)
        return found.get(str(uid), {}).get(data_code, Accessible())

    async def type_levels(self, data_codes: Collection[str], uid: str | UUID) -> dict[str, str]:
        """{编码: 对它下面全部数据的级别}；没登记的编码是 NONE。"""
        body = await self._call(
            "POST",
            "/data-permissions/type/batch",
            json={"data_codes": list(data_codes), "user_id": str(uid)},
        )
        return {c: str(body["levels"].get(c) or Level.NONE.name) for c in data_codes}

    async def acl(self, data_code: str, data_ids: Collection[str]) -> dict[str, list[GrantInfo]]:
        """{数据 id: 授权明细}；还没登记的是空列表。"""
        out: dict[str, list[GrantInfo]] = {}
        for ids in _batches(dict.fromkeys(data_ids)):
            body = await self._call(
                "POST",
                "/data-permissions/acl/batch",
                missing={"items": {}},
                json={"data_code": data_code, "data_ids": ids},
            )
            out |= {i: list(body["items"].get(i) or ()) for i in ids}
        return out

    async def holders(
        self, data_code: str, data_id: str, *, min_level: str = "READ"
    ) -> list[HolderInfo]:
        """实际有权限的人（部门、「全部」级别都展开到人）。"""
        params = {"data_code": data_code, "data_id": data_id, "min": min_level}
        rows = await self._call("GET", "/data-permissions/holders", missing=(), params=params)
        return list(rows or ())

    # ───────────────────────────── 数据权限：改

    async def write(
        self,
        data_code: str,
        grants: Mapping[str, Sequence[Grant]],
        *,
        names: Mapping[str, str] | None = None,
        operator: str | UUID | None = None,
    ) -> None:
        """给一批数据写授权，每批一个事务：有一条不合规就都不写。

        数据还没有授权时不用 operator，但要有一条 OWNER；之后 operator 必须是它的 Owner。
        """
        for ids in _batches(grants):
            body: dict[str, Any] = {
                "data_code": data_code,
                "objects": [
                    {
                        "data_id": i,
                        "data_name": _name((names or {}).get(i)),
                        "grants": [g.as_json() for g in grants[i]],
                    }
                    for i in ids
                ],
                "operator_id": str(operator) if operator else None,
            }
            await self._call("POST", "/data-permissions/objects/batch", json=body)

    async def register(self, data_code: str, data_id: str, name: str, owner: str | UUID) -> None:
        """登记一条数据，owner 是它的第一个 Owner。已经登记过的 → NOT_OWNER。"""
        await self.write(
            data_code, {data_id: [Grant.user("OWNER", str(owner))]}, names={data_id: name}
        )

    async def update_grant(
        self,
        acl_id: str,
        operator: str | UUID,
        *,
        level: str | None = None,
        include_sub: bool | None = None,
    ) -> None:
        body: dict[str, Any] = {"operator_id": str(operator)}
        if level is not None:
            body["permission"] = level
        if include_sub is not None:
            body["include_sub"] = include_sub
        await self._call("PATCH", f"/data-permissions/acl/{acl_id}", json=body)

    async def revoke(self, acl_id: str, operator: str | UUID) -> None:
        """收回一条授权。不存在 → NOT_FOUND。"""
        params = {"operator_id": str(operator)}
        await self._call("DELETE", f"/data-permissions/acl/{acl_id}", params=params)

    async def revoke_many(self, acl_ids: Collection[str], operator: str | UUID) -> None:
        """收回一批（可以落在不同的数据上）；已经不在的跳过。"""
        for ids in _batches(acl_ids):
            body = {"acl_ids": ids, "operator_id": str(operator)}
            await self._call("POST", "/data-permissions/acl/revoke", json=body)

    async def rename(self, data_code: str, data_id: str, name: str) -> None:
        """改数据的显示名；还没登记的不用管。"""
        body = {"data_code": data_code, "data_id": data_id, "data_name": _name(name)}
        await self._call("PATCH", "/data-objects", missing=None, json=body)

    async def drop(self, data_code: str, data_ids: Collection[str]) -> None:
        """删掉这些数据和它们的全部授权；没登记过的跳过。"""
        for ids in _batches(data_ids):
            body = {"data_code": data_code, "data_ids": ids}
            await self._call("POST", "/data-permissions/objects/delete", missing=None, json=body)


def _batches(items: Collection[str] | Mapping[str, Any]) -> Iterator[list[str]]:
    rows = list(items)
    for i in range(0, len(rows), BATCH_MAX):
        yield rows[i : i + BATCH_MAX]


def _name(raw: str | None) -> str | None:
    return raw[:NAME_MAX] if raw is not None else None


def _is_uuid(raw: str) -> bool:
    try:
        UUID(raw)
    except ValueError:
        return False
    return True
