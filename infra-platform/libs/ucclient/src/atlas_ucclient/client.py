from __future__ import annotations

import copy
import logging
from collections.abc import Callable, Collection, Iterator, Mapping, Sequence
from typing import Any, Final, Self
from uuid import UUID

import httpx
from atlas_servicekit import internal_client

from .faults import Fault, UserCenterFault, classify
from .i18n import t
from .models import (
    Accessible,
    AuthzSnapshot,
    CreatedDigital,
    DeptInfo,
    DigitalEmployeeInfo,
    DigitalGrants,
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

BATCH_MAX = 500
NAME_MAX = 100
_USERS_PAGE = 200
_TENANT_HEADER = "X-Tenant-Id"
_RAISE: Final = object()


def identity_headers(app_code: str, tenant: UUID, uid: str | UUID | None = None) -> dict[str, str]:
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
        self._base_url = base_url if callable(base_url) else lambda: base_url
        self._app_name = app_name
        self._identity = identity
        self._to_error = to_error
        self._http = internal_client("usercenter", timeout=timeout, transport=transport)

    async def aclose(self) -> None:
        await self._http.aclose()

    def acting(self, headers: Mapping[str, str]) -> Self:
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
        headers = dict(self._identity())
        if tenant is not None:
            headers[_TENANT_HEADER] = str(tenant)
        url = f"{self._base_url().rstrip('/')}/open/v1{path}"
        try:
            r = await self._http.request(method, url, headers=headers, **kw)
        except httpx.HTTPError as exc:
            logger.warning("用户中心不可达：%s %s：%s", method, path, exc)
            fault = UserCenterFault(Fault.UNAVAILABLE, t("fault.unavailable"))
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
        message = (
            {
                Fault.UNAVAILABLE: t("fault.unavailable"),
                Fault.APP_NOT_ENABLED: t("fault.appNotEnabled", app=self._app_name),
            }.get(kind)
            or body.get("message")
            or t("fault.refused")
        )
        details = body.get("details")
        return UserCenterFault(
            kind,
            message,
            code=code,
            status=r.status_code,
            details=details if isinstance(details, dict) else None,
        )

    async def authz(self, uid: str | UUID, tenant: UUID | None = None) -> AuthzSnapshot:
        body = await self._call(
            "GET", f"/users/{uid}/authz", tenant=tenant, not_found=(401, 404, 422)
        )
        return AuthzSnapshot.of(body)

    async def user(self, uid: str | UUID) -> UserDetail | None:
        return await self._call("GET", f"/users/{uid}", missing=None, not_found=(404, 422))

    async def user_by_account(self, account: str) -> UserDetail | None:
        return await self._call("GET", f"/users/by-account/{account}", missing=None)

    async def users(self, uids: Collection[str]) -> dict[str, UserInfo]:
        wanted = [u for u in dict.fromkeys(uids) if _is_uuid(u)]
        out: dict[str, UserInfo] = {}
        for ids in _batches(wanted):
            rows = await self._call("POST", "/users/batch", json={"ids": ids})
            out |= {str(u["id"]): u for u in rows or ()}
        return out

    async def phones(self, uids: Collection[str]) -> dict[str, str | None]:
        wanted = [u for u in dict.fromkeys(uids) if _is_uuid(u)]
        out: dict[str, str | None] = {}
        for ids in _batches(wanted):
            rows = await self._call("POST", "/users/phones", json={"ids": ids})
            out |= {str(u["id"]): u["phone"] for u in rows or ()}
        return out

    async def search_users(
        self, q: str | None, *, size: int = 20, types: str = "human"
    ) -> list[UserInfo]:
        params = {"q": q or "", "size": size, "types": types}
        return list((await self._call("GET", "/users", params=params))["items"])

    async def users_page(
        self, q: str | None, *, page: int, size: int, types: str = "human"
    ) -> tuple[list[UserInfo], int]:
        params = {"q": q or "", "page": page, "size": size, "types": types}
        body = await self._call("GET", "/users", params=params)
        return list(body["items"]), int(body["total"])

    async def all_users(self, *, types: str = "human") -> list[UserInfo]:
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
        return list(await self._call("GET", "/depts/tree") or ())

    async def tenants(self) -> list[TenantInfo]:
        return list(await self._call("GET", "/tenants") or ())

    async def create_digital_employee(
        self, *, external_ref: str, name: str, owner: str | UUID, description: str | None = None
    ) -> DigitalEmployeeInfo:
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

    async def created_digital_employees(self) -> list[CreatedDigital]:
        out: list[CreatedDigital] = []
        while True:
            params = {"size": BATCH_MAX} | ({"after": out[-1]["id"]} if out else {})
            rows = await self._call("GET", "/digital-employees/created", params=params) or ()
            out.extend(rows)
            if len(rows) < BATCH_MAX:
                return out

    async def granted_to_digital_employees(self, uids: Collection[str]) -> dict[str, DigitalGrants]:
        out: dict[str, DigitalGrants] = {}
        for ids in _batches(dict.fromkeys(uids)):
            out |= await self._call("POST", "/digital-employees/granted", json={"ids": ids})
        return out

    async def retire_digital_employee(self, uid: str | UUID) -> bool:
        """注销一个本应用建的数字员工；已经没有了也算成功。False：Git 账号还没有关掉，稍后再来。"""
        gone = {"retired": True}
        body = await self._call("DELETE", f"/digital-employees/{uid}", missing=gone)
        return bool(body["retired"])

    async def levels(
        self, data_code: str, data_ids: Collection[str], uid: str | UUID
    ) -> dict[str, str]:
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
        body = await self._call(
            "POST",
            "/data-permissions/type/batch",
            json={"data_codes": list(data_codes), "user_id": str(uid)},
        )
        return {c: str(body["levels"].get(c) or Level.NONE.name) for c in data_codes}

    async def acl(self, data_code: str, data_ids: Collection[str]) -> dict[str, list[GrantInfo]]:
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
        params = {"data_code": data_code, "data_id": data_id, "min": min_level}
        rows = await self._call("GET", "/data-permissions/holders", missing=(), params=params)
        return list(rows or ())

    async def rosters(self, data_code: str, data_ids: Collection[str]) -> dict[str, dict[str, str]]:
        out: dict[str, dict[str, str]] = {}
        for ids in _batches(dict.fromkeys(data_ids)):
            body = await self._call(
                "POST",
                "/data-permissions/rosters/batch",
                json={"data_code": data_code, "data_ids": ids},
            )
            out |= body["rosters"]
        return out

    async def write(
        self,
        data_code: str,
        grants: Mapping[str, Sequence[Grant]],
        *,
        names: Mapping[str, str] | None = None,
        operator: str | UUID | None = None,
    ) -> None:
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
        params = {"operator_id": str(operator)}
        await self._call("DELETE", f"/data-permissions/acl/{acl_id}", params=params)

    async def revoke_many(self, acl_ids: Collection[str], operator: str | UUID) -> None:
        for ids in _batches(acl_ids):
            body = {"acl_ids": ids, "operator_id": str(operator)}
            await self._call("POST", "/data-permissions/acl/revoke", json=body)

    async def rename(self, data_code: str, data_id: str, name: str) -> None:
        body = {"data_code": data_code, "data_id": data_id, "data_name": _name(name)}
        await self._call("PATCH", "/data-objects", missing=None, json=body)

    async def drop(self, data_code: str, data_ids: Collection[str]) -> None:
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
