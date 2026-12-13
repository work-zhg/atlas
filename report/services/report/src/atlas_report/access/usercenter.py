"""UserCenterGateway：本服务里唯一调用户中心的地方（防腐层，c4-model/report/code-access.html）。

    授权快照     GET /open/v1/users/{uid}/authz：所属企业、能不能进报表平台、操作码
    数据权限     GET /open/v1/data-permissions/accessible：「报表数据集」编码级 + 逐个私有数据集
    数据对象     私有数据集登记（所有者 OWNER）、改名、注销；找谁申请（holders，OWNER）
    显示名       GET /open/v1/users/{uid}

★ 以本应用的身份调（X-Caller-App: report），带上企业和操作人（X-Tenant-Id、X-Uid）。内网免令牌。
★ 错误口径：不在这个企业 / 不存在 → 401；不可达、5xx → 503，一律不放行。
"""

from __future__ import annotations

import logging
import time
from typing import Any
from uuid import UUID

import httpx

from ..errors import ReportError, Unauthorized, Unavailable
from .caller import GrantSnapshot

__all__ = ["UserCenterGateway"]

logger = logging.getLogger(__name__)

_PAGE = 500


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
        #: (企业, uid) → (到期, 显示名)：看板主人这类显示名，5 分钟
        self._names: dict[tuple[UUID, str], tuple[float, str]] = {}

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

    # ── 授权快照

    async def snapshot(self, uid: str, tenant: UUID) -> GrantSnapshot:
        r = await self._call("GET", f"/users/{uid}/authz", tenant, uid)
        if r.status_code in (401, 404, 422):
            raise Unauthorized("NOT_LOGGED_IN", "请先登录")
        if r.status_code >= 400:
            logger.warning("授权快照返回 %s：%s", r.status_code, r.text[:200])
            raise Unavailable("UC_UNAVAILABLE", "暂时无法校验权限，请稍后重试")
        body = r.json()
        user = body.get("user") or {}
        if user.get("status") == "disabled":
            raise Unauthorized("ACCOUNT_DISABLED", "账号已停用")
        if user.get("tenant_id") != str(tenant):
            raise Unauthorized("TENANT_MISMATCH", "请求头里的企业和用户所属的不一致")
        can_access = bool(body.get("can_access"))
        all_datasets, datasets = (
            await self._datasets(uid, tenant) if can_access else (False, frozenset[UUID]())
        )
        return GrantSnapshot(
            tenant_uuid=tenant,
            name=str(user.get("name") or ""),
            account=str(user.get("account") or ""),
            can_access=can_access,
            operations=frozenset(str(p) for p in body.get("permissions") or ()),
            all_datasets=all_datasets,
            datasets=datasets,
        )

    async def _datasets(self, uid: str, tenant: UUID) -> tuple[bool, frozenset[UUID]]:
        """一次取齐：「全部报表数据集」编码级授权 + 授给单个私有数据集的（至少只读）。"""
        found: set[UUID] = set()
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
                    "size": _PAGE,
                },
            )
            if r.status_code >= 400:
                # 数据编码还没登记进用户中心：当作一个私有数据集都看不了
                logger.warning(
                    "取「报表数据集」数据权限失败（%s）：%s", r.status_code, r.text[:200]
                )
                return False, frozenset()
            data = r.json()
            items = data.get("items") or []
            for item in items:
                try:
                    found.add(UUID(str(item["data_id"])))
                except (KeyError, ValueError):
                    continue
            if not items or page * _PAGE >= int(data.get("total") or 0):
                type_level = str(data.get("type_permission") or "NONE").upper()
                return type_level != "NONE", frozenset(found)
            page += 1

    # ── 私有数据集的数据对象

    async def register(
        self, tenant: UUID, operator: str, dataset_uuid: UUID, name: str, owner: str
    ) -> None:
        """登记成「报表数据集」的一个数据对象，所有者是 OWNER（用户中心规定第一条授权必须有
        Owner）。已经登记过就再写一次授权，结果一样。"""
        r = await self._call(
            "POST",
            "/data-permissions/batch",
            tenant,
            operator,
            json={
                "data_code": self.data_code,
                "data_id": str(dataset_uuid),
                "data_name": name[:100],
                "grants": [{"permission": "OWNER", "subject_type": "USER", "subject_id": owner}],
            },
        )
        if r.status_code >= 400:
            raise ReportError(
                "UC_REGISTER_FAILED",
                f"在用户中心登记这个私有数据集失败（{r.status_code}）：{_message(r)}",
            )

    async def rename(self, tenant: UUID, dataset_uuid: UUID, name: str) -> None:
        r = await self._call(
            "PATCH",
            "/data-objects",
            tenant,
            json={
                "data_code": self.data_code,
                "data_id": str(dataset_uuid),
                "data_name": name[:100],
            },
        )
        if r.status_code >= 400 and r.status_code != 404:
            logger.warning("用户中心改数据集名失败（%s）：%s", r.status_code, r.text[:200])

    async def unregister(self, tenant: UUID, dataset_uuid: UUID) -> None:
        """删掉这个数据对象和它上面的全部授权（没有就算了）。"""
        r = await self._call(
            "DELETE",
            "/data-permissions",
            tenant,
            params={"data_code": self.data_code, "data_id": str(dataset_uuid)},
        )
        if r.status_code >= 400 and r.status_code != 404:
            raise ReportError(
                "UC_UNREGISTER_FAILED",
                f"在用户中心注销这个数据集失败（{r.status_code}）：{_message(r)}",
            )

    async def owners(self, tenant: UUID, dataset_uuid: UUID) -> list[str]:
        """找谁申请：这个数据对象的所有者（显示名）。查不到就空。"""
        try:
            r = await self._call(
                "GET",
                "/data-permissions/holders",
                tenant,
                params={"data_code": self.data_code, "data_id": str(dataset_uuid), "min": "OWNER"},
            )
        except Unavailable:
            return []
        if r.status_code >= 400:
            return []
        out: list[str] = []
        for h in r.json() or []:
            user = h.get("user") or {}
            out.append(str(user.get("name") or user.get("account") or ""))
        return [n for n in out if n]

    # ── 显示名

    async def names(self, tenant: UUID, uids: list[str]) -> dict[str, str]:
        """看板主人这类显示名。查不到的原样给 uid；用户中心连不上也不挡列表。"""
        now = time.monotonic()
        out: dict[str, str] = {}
        for uid in dict.fromkeys(u for u in uids if u):
            hit = self._names.get((tenant, uid))
            if hit and hit[0] > now:
                out[uid] = hit[1]
                continue
            name = uid
            try:
                r = await self._call("GET", f"/users/{uid}", tenant)
                if r.status_code < 400:
                    body = r.json()
                    name = str(body.get("name") or body.get("account") or uid)
            except Unavailable:
                out[uid] = uid
                continue
            if len(self._names) > 10_000:
                self._names.clear()
            self._names[(tenant, uid)] = (now + 300, name)
            out[uid] = name
        return out


def _message(r: httpx.Response) -> str:
    try:
        return str(r.json().get("message") or r.text[:200])
    except ValueError:
        return r.text[:200]
