"""UserCenterGateway：本服务里唯一调用户中心的地方（防腐层，c4-model/coderepo/code-access.html）。

    授权快照     GET /open/v1/users/{uid}/authz：能不能用「代码仓库」、所属租户、是否停用
    实例级别     GET /open/v1/data-permissions/accessible：「代码仓库实例」编码级 + 逐个实例
    成员目录     GET /open/v1/users?types=human,digital、/open/v1/users/{uid}、/open/v1/depts/tree，
                 POST /open/v1/users/batch（一批人，含已停用的）
    数据对象     接入实例时登记（接入人是 Owner）、断开时删掉

★ 以本应用的身份调（X-Caller-App: coderepo），带上租户和操作人（X-Tenant-Id、X-Uid）。内网免令牌。
★ 错误口径：不在这个租户 / 不存在 → 401；不可达、5xx → 503，一律不放行。
"""

from __future__ import annotations

import logging
from typing import Any
from uuid import UUID

import httpx

from ..errors import CodeRepoError, Unauthorized, Unavailable
from .actor import AuthSnapshot
from .levels import InstanceLevel

__all__ = ["UserCenterGateway"]

logger = logging.getLogger(__name__)

_PAGE = 200
#: 一次最多查多少个用户（用户中心接口的上限）
_BATCH = 500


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
        self._http = httpx.AsyncClient(
            base_url=base_url.rstrip("/"), timeout=timeout, transport=transport, trust_env=False
        )

    async def aclose(self) -> None:
        await self._http.aclose()

    def _headers(self, tenant: UUID, uid: str | None) -> dict[str, str]:
        h = {"X-Caller-App": self.app_code, "X-Tenant-Id": str(tenant)}
        if uid:
            h["X-Uid"] = uid
        return h

    async def _call(
        self, method: str, path: str, tenant: UUID, uid: str | None = None, **kw: Any
    ) -> httpx.Response:
        try:
            r = await self._http.request(
                method, f"/open/v1{path}", headers=self._headers(tenant, uid), **kw
            )
        except httpx.HTTPError as exc:
            logger.warning("用户中心不可达：%s %s：%s", method, path, exc)
            raise Unavailable("UC_UNAVAILABLE", "用户中心暂时连不上，请稍后重试") from exc
        if r.status_code >= 500:
            logger.warning("用户中心返回 %s：%s %s", r.status_code, method, path)
            raise Unavailable("UC_UNAVAILABLE", "用户中心暂时不可用，请稍后重试")
        return r

    # ── 授权快照与实例级别

    async def snapshot(self, uid: str, tenant: UUID) -> AuthSnapshot:
        r = await self._call("GET", f"/users/{uid}/authz", tenant, uid)
        if r.status_code in (401, 404):
            raise Unauthorized("NOT_LOGGED_IN", "请先登录")
        if r.status_code >= 400:
            logger.warning("授权快照返回 %s：%s", r.status_code, r.text[:200])
            raise Unavailable("UC_UNAVAILABLE", "暂时无法校验权限，请稍后重试")
        body = r.json()
        user = body.get("user") or {}
        if user.get("status") == "disabled":
            raise Unauthorized("ACCOUNT_DISABLED", "账号已停用")
        if user.get("tenant_id") != str(tenant):
            raise Unauthorized("TENANT_MISMATCH", "请求头里的租户和用户所属的不一致")
        can_access = bool(body.get("can_access"))
        all_level, by_instance = (
            await self._levels(uid, tenant) if can_access else (InstanceLevel.NONE, {})
        )
        return AuthSnapshot(
            name=str(user.get("name") or ""),
            account=str(user.get("account") or ""),
            can_access=can_access,
            all_level=all_level,
            by_instance=by_instance,
        )

    async def _levels(
        self, uid: str, tenant: UUID
    ) -> tuple[InstanceLevel, dict[UUID, InstanceLevel]]:
        """一次取齐：编码级授权（「全部实例」）+ 授给单个实例的。"""
        levels: dict[UUID, InstanceLevel] = {}
        page = 1
        while True:
            r = await self._call(
                "GET",
                "/data-permissions/accessible",
                tenant,
                uid,
                params={
                    "data_code": self.data_code,
                    "user_id": uid,
                    "min": "READ",
                    "scope": "all",
                    "page": page,
                    "size": 500,
                },
            )
            if r.status_code >= 400:
                # 数据编码还没登记进用户中心：当作没有任何实例权限
                logger.warning(
                    "取「代码仓库实例」数据权限失败（%s）：%s", r.status_code, r.text[:200]
                )
                return InstanceLevel.NONE, {}
            data = r.json()
            items = data.get("items") or []
            for item in items:
                try:
                    levels[UUID(str(item["data_id"]))] = InstanceLevel.parse(item.get("permission"))
                except (KeyError, ValueError):
                    continue
            if not items or page * 500 >= int(data.get("total") or 0):
                return InstanceLevel.parse(data.get("type_permission")), levels
            page += 1

    # ── 成员目录

    async def users(self, tenant: UUID) -> list[dict[str, Any]]:
        """本租户（应用范围内）未停用的人和数字员工，全部页。"""
        out: list[dict[str, Any]] = []
        page = 1
        while True:
            r = await self._call(
                "GET",
                "/users",
                tenant,
                params={"types": "human,digital", "page": page, "size": _PAGE},
            )
            if r.status_code >= 400:
                raise _rejected(r, "取成员目录")
            data = r.json()
            items = data.get("items") or []
            out.extend(items)
            if not items or len(out) >= int(data.get("total") or 0):
                return out
            page += 1

    async def user(self, uid: str, tenant: UUID) -> dict[str, Any] | None:
        """单个用户（含已停用的）。不存在、不在这个租户 → None。"""
        r = await self._call("GET", f"/users/{uid}", tenant)
        if r.status_code in (404, 422):
            return None
        if r.status_code >= 400:
            raise _rejected(r, "查用户")
        return dict(r.json())

    async def users_by_ids(self, tenant: UUID, uids: list[str]) -> list[dict[str, Any]]:
        """一批用户（含已停用的），一次取回；查不到的不在结果里。没有部门路径，只有部门 id。"""
        out: list[dict[str, Any]] = []
        for i in range(0, len(uids), _BATCH):
            r = await self._call("POST", "/users/batch", tenant, json={"ids": uids[i : i + _BATCH]})
            if r.status_code >= 400:
                raise _rejected(r, "查一批用户")
            out.extend(r.json() or [])
        return out

    async def depts(self, tenant: UUID) -> list[dict[str, Any]]:
        r = await self._call("GET", "/depts/tree", tenant)
        if r.status_code >= 400:
            logger.warning("取部门树失败（%s）：%s", r.status_code, r.text[:200])
            return []
        return list(r.json() or [])

    # ── 数据对象：一个实例一条

    async def register_instance(
        self, uid: str, tenant: UUID, instance_uuid: UUID, name: str
    ) -> None:
        """登记成「代码仓库实例」的一条数据，接入的人是它的 Owner —— 之后才能按单个实例授权
        （用户中心规定数据的第一条授权必须有 Owner）。"""
        r = await self._call(
            "POST",
            "/data-permissions/batch",
            tenant,
            uid,
            json={
                "data_code": self.data_code,
                "data_id": str(instance_uuid),
                "data_name": name[:100],
                "grants": [{"permission": "OWNER", "subject_type": "USER", "subject_id": uid}],
            },
        )
        if r.status_code >= 400:
            raise CodeRepoError(
                "UC_REGISTER_FAILED",
                f"在用户中心登记这个实例失败（{r.status_code}）：{_message(r)}",
            )

    async def rename_instance(self, tenant: UUID, instance_uuid: UUID, name: str) -> None:
        r = await self._call(
            "PATCH",
            "/data-objects",
            tenant,
            json={
                "data_code": self.data_code,
                "data_id": str(instance_uuid),
                "data_name": name[:100],
            },
        )
        if r.status_code >= 400 and r.status_code != 404:
            logger.warning("用户中心改实例名失败（%s）：%s", r.status_code, r.text[:200])

    async def drop_instance(self, tenant: UUID, instance_uuid: UUID) -> None:
        """删掉这条数据和它上面的全部授权（没有就算了）。"""
        r = await self._call(
            "DELETE",
            "/data-permissions",
            tenant,
            params={"data_code": self.data_code, "data_id": str(instance_uuid)},
        )
        if r.status_code >= 400 and r.status_code != 404:
            logger.warning("用户中心删实例数据失败（%s）：%s", r.status_code, r.text[:200])


def _message(r: httpx.Response) -> str:
    try:
        return str(r.json().get("message") or r.text[:200])
    except ValueError:
        return r.text[:200]


def _rejected(r: httpx.Response, what: str) -> Unavailable:
    logger.warning("用户中心拒绝了%s（%s）：%s", what, r.status_code, r.text[:200])
    return Unavailable("UC_REJECTED", f"用户中心拒绝了{what}：{_message(r)}")
