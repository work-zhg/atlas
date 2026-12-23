"""用户中心开放接口的唯一客户端（c4-model/knowledge/code-access.html · UserCenterGateway）。

    授权快照    GET /open/v1/users/{id}/authz
                操作码、角色、所属租户（按 auth-uid + 租户缓存）
    数据权限    /open/v1/data-permissions*
                库级权限，数据编码 AtlasKnowledgeBase（perms.py）
    用户        POST /open/v1/users/batch
                知识集维护人姓名

★ 读权限、读用户一律走批量接口（.../batch）：一轮检索的库、一页的维护人一次问完，
  调用次数不随个数增长。

以 Atlas 应用的身份调（知识库是 Atlas 的数据，数据编码登记在它名下）：内网免令牌，请求头写
X-Caller-App: atlas，并透传本次调用的身份请求头（auth.IdentityRelay）。

错误只有一套口径（原来三类调用分在三个模块，各自映射，规则不完全一致）：
    不可达、5xx、意外的 401 / 403            Unavailable（503）—— 一律不放行
    OWNER_REQUIRED、NOT_DATA_OWNER            Forbidden；LAST_DATA_OWNER → Conflict
    404                                       NotFound（授权快照的 401 也是：这个人不在这个租户里）
    其他 4xx                                  Invalid
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Callable, Collection, Coroutine, Hashable, Iterator, Mapping, Sequence
from typing import Any
from uuid import UUID

import httpx
from atlas_tenancy import TENANT_HEADER

from ..errors import Conflict, Forbidden, Invalid, NotFound, Unavailable
from .auth import IdentityRelay
from .perms import DATA_CODE, Grant

__all__ = ["UserCenterGateway"]

logger = logging.getLogger(__name__)

#: 用户中心批量接口一次最多收多少个 id
BATCH_MAX = 500


def _batches(ids: Collection[str]) -> Iterator[list[str]]:
    rows = list(ids)
    for i in range(0, len(rows), BATCH_MAX):
        yield rows[i : i + BATCH_MAX]


class _Cache:
    """键 → (过期时刻, 结果)。只缓存成功结果；同一个键同时未命中时只问一次用户中心（单飞）。

    ★ 按批取（get_many）：已缓存的直接给，别的请求正在问的跟着等，剩下的合成一次问。
    ★ 单飞：一个请求断开（被取消）时查询照样做完，同时在等的其它请求不受连累（shield）。
    ★ 本进程改了权限（clear）时代数加一：改完之前发出的查询不写回缓存，之后来的也不跟着它等。
    """

    def __init__(self) -> None:
        self._rows: dict[Hashable, tuple[float, Any]] = {}
        self._inflight: dict[Hashable, asyncio.Task[Any]] = {}
        self._generation = 0

    async def get(
        self, key: Hashable, ttl: float, load: Callable[[], Coroutine[Any, Any, Any]]
    ) -> Any:
        async def one(_missing: Sequence[Hashable]) -> dict[Hashable, Any]:
            return {key: await load()}

        return (await self.get_many([key], ttl, one))[key]

    async def get_many[K: Hashable](
        self,
        keys: Collection[K],
        ttl: float,
        load: Callable[[Sequence[K]], Coroutine[Any, Any, Mapping[K, Any]]],
    ) -> dict[K, Any]:
        """load(没命中的键) → {键: 结果}，要给全。"""
        now = time.monotonic()
        out: dict[K, Any] = {}
        waiting: dict[K, asyncio.Task[Mapping[Any, Any]]] = {}
        missing: list[K] = []
        for key in dict.fromkeys(keys):
            row = self._rows.get(key)
            if row is not None and row[0] >= now:
                out[key] = row[1]
            elif (task := self._inflight.get(key)) is not None:
                waiting[key] = task
            else:
                missing.append(key)
        if missing:
            task = asyncio.create_task(self._load(missing, ttl, load))
            for key in missing:
                self._inflight[key] = waiting[key] = task

            def _done(t: asyncio.Task[Any]) -> None:
                for key in missing:
                    if self._inflight.get(key) is t:
                        del self._inflight[key]
                if not t.cancelled():
                    t.exception()  # 取走：等它的请求都已断开时，不报「异常没人取」

            task.add_done_callback(_done)
        for key, task in waiting.items():
            out[key] = (await asyncio.shield(task))[key]
        return out

    async def _load[K: Hashable](
        self,
        keys: Sequence[K],
        ttl: float,
        load: Callable[[Sequence[K]], Coroutine[Any, Any, Mapping[K, Any]]],
    ) -> Mapping[K, Any]:
        generation = self._generation
        values = await load(keys)
        if ttl > 0 and generation == self._generation:
            if len(self._rows) > 10_000:
                self._rows.clear()
            until = time.monotonic() + ttl
            self._rows.update({k: (until, values[k]) for k in keys})
        return values

    def clear(self) -> None:
        self._generation += 1
        self._rows.clear()
        self._inflight.clear()


class UserCenterGateway:
    """实现 perms.DataPermissions；另有授权快照、用户与部门。"""

    def __init__(
        self,
        base_url: str,
        *,
        snapshot_ttl_s: float = 30.0,
        data_level_ttl_s: float = 10.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._http = httpx.AsyncClient(
            base_url=base_url.rstrip("/"), timeout=10.0, trust_env=False, transport=transport
        )
        self._snapshots = _Cache()
        self._ttl = snapshot_ttl_s
        #: 数据权限（某人对某库的级别、某人可读哪些库）：检索每次都要问，人一多用户中心扛不住
        #: （多人验证 2026-12-14 #1）。本进程改权限时清空
        self._levels = _Cache()
        self._levels_ttl = data_level_ttl_s

    async def aclose(self) -> None:
        await self._http.aclose()

    async def _call(
        self,
        method: str,
        path: str,
        *,
        headers: dict[str, str] | None = None,
        not_found: tuple[int, ...] = (404,),
        **kw: Any,
    ) -> Any:
        try:
            r = await self._http.request(
                method, path, headers={**IdentityRelay.outbound_headers(), **(headers or {})}, **kw
            )
        except httpx.HTTPError as exc:
            logger.warning("用户中心不可达：%s %s：%s", method, path, exc)
            raise _unavailable() from exc
        if r.status_code < 400:
            return r.json() if r.content else None
        body = r.json() if "json" in r.headers.get("content-type", "") else {}
        code = str(body.get("code", ""))
        message = str(body.get("message") or "用户中心拒绝了请求")
        if code in ("OWNER_REQUIRED", "NOT_DATA_OWNER"):
            raise Forbidden(message)
        if code == "LAST_DATA_OWNER":
            raise Conflict(message)
        if r.status_code in not_found:
            raise NotFound(message)
        if r.status_code < 500 and r.status_code not in (401, 403):
            raise Invalid(message)
        logger.warning("用户中心拒绝了开放接口调用：%s %s", r.status_code, r.text[:200])
        raise _unavailable()

    # ------------------------------------------------------------------ 授权快照

    async def snapshot(self, auth_uid: str, tenant: UUID) -> dict[str, Any]:
        """这个人在这个租户里的授权快照。不在这个租户、停用、不存在 → NotFound。"""

        async def load() -> dict[str, Any]:
            return dict(
                await self._call(
                    "GET",
                    f"/open/v1/users/{auth_uid}/authz",
                    headers={TENANT_HEADER: str(tenant)},
                    not_found=(401, 404),
                )
            )

        return dict(await self._snapshots.get((auth_uid, tenant), self._ttl, load))

    # ------------------------------------------------------------------ 用户

    async def user_names(self, user_ids: Collection[str]) -> dict[str, str]:
        """→ {用户 id: 姓名}（知识集维护人显示用）；查不到的不在结果里。"""
        # 用户 id 都是 uuid：不是的（历史数据）用户中心里不会有，混在一批里会让整批被拒
        wanted = [u for u in dict.fromkeys(user_ids) if _is_uuid(u)]
        out: dict[str, str] = {}
        for ids in _batches(wanted):
            for u in await self._call("POST", "/open/v1/users/batch", json={"ids": ids}):
                out[str(u["id"])] = str(u.get("name") or u.get("account") or u["id"])
        return out

    # ------------------------------------------------------------------ 数据权限（DataPermissions）

    def _tenant(self) -> str | None:
        """缓存键里的租户：跟着出站请求头去用户中心的那个。"""
        return IdentityRelay.outbound_headers().get(TENANT_HEADER)

    async def levels(self, user_id: str, dataset_ids: Collection[str]) -> dict[str, str]:
        tenant = self._tenant()
        found = await self._levels.get_many(
            [("level", tenant, user_id, d) for d in dataset_ids],
            self._levels_ttl,
            lambda missing: self._check(user_id, missing),
        )
        return {key[-1]: level for key, level in found.items()}

    async def _check(
        self, user_id: str, keys: Sequence[tuple[str, str | None, str, str]]
    ) -> dict[tuple[str, str | None, str, str], str]:
        levels: dict[str, str] = {}
        try:
            for ids in _batches([key[-1] for key in keys]):
                r = await self._call(
                    "POST",
                    "/open/v1/data-permissions/check/batch",
                    json={"data_code": DATA_CODE, "data_ids": ids, "user_id": user_id},
                )
                levels.update(r["levels"])
        except NotFound:  # 用户中心里没有这个人（如数字员工已删除）：一个库都没有权限
            levels = {}
        return {key: levels.get(key[-1], "NONE") for key in keys}

    async def accessible(self, user_id: str, min_level: str = "READ") -> tuple[dict[str, str], str]:
        key = ("accessible", self._tenant(), user_id, min_level)
        levels, type_level = await self._levels.get(
            key, self._levels_ttl, lambda: self._accessible(user_id, min_level)
        )
        return dict(levels), type_level

    async def _accessible(self, user_id: str, min_level: str) -> tuple[dict[str, str], str]:
        """一次取全（不分页）。有「全部知识库」授权的，逐个库不展开，只给编码级的级别。"""
        r = await self._call(
            "POST",
            "/open/v1/data-permissions/accessible/batch",
            json={"data_codes": [DATA_CODE], "user_ids": [user_id], "min": min_level},
        )
        mine = r["users"].get(user_id)
        if mine is None:  # 用户中心里没有这个人
            return {}, "NONE"
        granted = mine[DATA_CODE]
        return dict(granted["items"]), str(granted["type_permission"])

    @staticmethod
    def _grants(grants: list[Grant]) -> list[dict[str, Any]]:
        return [
            {
                "permission": g.level,
                "subject_type": g.subject_type.upper(),
                "subject_id": g.subject_id,
                "include_sub": g.include_sub,
            }
            for g in grants
        ]

    async def _change(self, method: str, path: str, **kw: Any) -> None:
        """改权限：不管成没成（超时的可能已经改了），改完清空本进程的权限缓存。

        ★ 清在改之后：改之前清，清完到改完之间问回来的旧级别会再缓存一整个 TTL。
        """
        try:
            await self._call(method, path, **kw)
        finally:
            self._levels.clear()

    async def create(self, dataset_id: str, name: str, grants: list[Grant]) -> None:
        await self._change(
            "POST",
            "/open/v1/data-permissions/batch",
            json={
                "data_code": DATA_CODE,
                "data_id": dataset_id,
                "data_name": name,
                "grants": self._grants(grants),
            },
        )

    async def acl(self, dataset_id: str) -> list[dict[str, Any]]:
        try:
            return list(
                await self._call(
                    "GET",
                    "/open/v1/data-permissions/acl",
                    params={"data_code": DATA_CODE, "data_id": dataset_id},
                )
            )
        except NotFound:
            return []

    async def grant(self, dataset_id: str, operator: str, grants: list[Grant]) -> None:
        await self._change(
            "POST",
            "/open/v1/data-permissions/batch",
            json={
                "data_code": DATA_CODE,
                "data_id": dataset_id,
                "operator_id": operator,
                "grants": self._grants(grants),
            },
        )

    async def update(
        self, acl_id: str, operator: str, *, level: str | None, include_sub: bool | None
    ) -> None:
        body: dict[str, Any] = {"operator_id": operator}
        if level is not None:
            body["permission"] = level
        if include_sub is not None:
            body["include_sub"] = include_sub
        await self._change("PATCH", f"/open/v1/data-permissions/acl/{acl_id}", json=body)

    async def revoke(self, acl_id: str, operator: str) -> None:
        await self._change(
            "DELETE", f"/open/v1/data-permissions/acl/{acl_id}", params={"operator_id": operator}
        )

    async def rename(self, dataset_id: str, name: str) -> None:
        try:
            await self._call(
                "PATCH",
                "/open/v1/data-objects",
                json={"data_code": DATA_CODE, "data_id": dataset_id, "data_name": name},
            )
        except NotFound:  # 还没登记：无事可做
            return

    async def cleanup(self, dataset_id: str) -> None:
        await self._change(
            "DELETE",
            "/open/v1/data-permissions",
            params={"data_code": DATA_CODE, "data_id": dataset_id},
        )


def _is_uuid(raw: str) -> bool:
    try:
        UUID(raw)
    except ValueError:
        return False
    return True


def _unavailable() -> Unavailable:
    return Unavailable("用户中心暂不可用，请稍后重试")
