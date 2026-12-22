"""私有模型的授权 = 用户中心数据权限（数据编码 Model，属于本服务这个应用，方案第 4 章）。

一个平台登记的模型是一条数据，数据标识就是模型名。公有模型也登记（改成私有时不用补），只是不写授权。
级别：
    READ   「使用」：能把这个私有模型选进自己的用户 Key
    OWNER  登记人（用户中心要求数据至少有一个所有者）；管理员靠「全部模型 · Owner」这条编码级授权
用户能用哪些私有模型由用户中心计算：授给本人 ∪ 授给所在部门 ∪ 授给上级部门且含下级 ∪ 编码级授权。

★ 都是一次问一批（几百把 Key 的持有人、一页私有模型的授权各一次请求），不逐个问。
★ 授权只管用户 Key：客户端 Key 由管理员直接分配，不看授权。
★ 结果短时缓存（SubjectsCache）；用户中心不可用时沿用上一次的结果并告警，超过 perm_stale_max_s
  仍然查不到才按暂时不可用处理。

两个实现：UCPermissions（用户中心）；测试里的内存实现（tests/modelgw_testkit.py）。
"""

from __future__ import annotations

import logging
import time
from collections.abc import Awaitable, Callable, Collection, Iterator
from dataclasses import dataclass
from typing import Any, Protocol

import httpx

from .auth import outbound_headers
from .errors import Conflict, Forbidden, Invalid, NotFound, Unavailable

logger = logging.getLogger(__name__)

__all__ = [
    "DATA_CODE",
    "LEVEL_RANK",
    "Grant",
    "Permissions",
    "SubjectInfo",
    "SubjectModels",
    "SubjectsCache",
    "UCPermissions",
    "subject_info",
]

#: 数据编码：只表达语义，不带应用名
DATA_CODE = "Model"
LEVEL_RANK = {"NONE": 0, "READ": 1, "WRITE": 2, "OWNER": 3}
#: 用户中心批量接口一次最多这么多个；更多的分批
BATCH_MAX = 500


def _batches(items: Collection[str]) -> Iterator[list[str]]:
    rows = list(items)
    for i in range(0, len(rows), BATCH_MAX):
        yield rows[i : i + BATCH_MAX]


@dataclass(frozen=True)
class Grant:
    level: str  # READ | OWNER
    subject_type: str  # user | dept
    subject_id: str
    include_sub: bool = False


@dataclass(frozen=True)
class SubjectModels:
    """用户能用（≥ READ）的私有模型。all_models = 有「全部模型」这类编码级授权。"""

    names: frozenset[str]
    all_models: bool = False

    def allows(self, model: str) -> bool:
        return self.all_models or model in self.names


@dataclass(frozen=True)
class SubjectInfo:
    """用户中心里的用户：Key 上记名字；被停用的人，他的用户 Key 一并停用。"""

    uid: str
    name: str
    active: bool


class Permissions(Protocol):
    async def usable(self, subjects: Collection[str]) -> dict[str, SubjectModels]:
        """每个用户能用哪些私有模型。没有任何权限的（含查不到、停用的）是空的 SubjectModels。"""
        ...

    async def register(self, model: str, display_name: str, owner: str) -> None:
        """登记数据对象，登记人成为所有者。已登记过（有授权）不算错：重新登记同名模型时沿用。"""
        ...

    async def rename(self, model: str, display_name: str) -> None: ...

    async def remove(self, model: str) -> None:
        """删除数据对象和它的全部授权（删除模型时）。"""
        ...

    async def acl(self, models: Collection[str]) -> dict[str, list[dict[str, Any]]]:
        """每个模型的授权；没登记的是空列表。"""
        ...

    async def grant(self, model: str, operator: str, grants: list[Grant]) -> None: ...

    async def revoke(self, acl_id: str, operator: str) -> None: ...

    async def holders(self, model: str) -> list[dict[str, Any]]:
        """实际持有「使用」的人（含经部门、编码级授权得来的），用户中心展开。"""
        ...

    async def users(self, user_ids: Collection[str]) -> dict[str, dict[str, Any]]:
        """{用户 id: 用户}；不存在的不在结果里。"""
        ...

    async def user_by_account(self, account: str) -> dict[str, Any] | None: ...


def _unavailable() -> Unavailable:
    return Unavailable("用户中心暂不可用，暂时无法校验模型的授权", code="AUTHZ_UNAVAILABLE")


class UCPermissions:
    """用户中心开放接口（/open/v1/data-permissions*、/open/v1/users/*）。"""

    def __init__(self, base_url: str, *, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._http = httpx.AsyncClient(
            base_url=base_url.rstrip("/"), timeout=10.0, trust_env=False, transport=transport
        )

    async def aclose(self) -> None:
        await self._http.aclose()

    async def _call(self, method: str, path: str, **kw: Any) -> Any:
        try:
            r = await self._http.request(method, path, headers=outbound_headers(), **kw)
        except httpx.HTTPError as exc:
            logger.warning("用户中心不可达：%s", exc)
            raise _unavailable() from exc
        if r.status_code < 400:
            return r.json() if r.content else None
        body = r.json() if "json" in r.headers.get("content-type", "") else {}
        code = str(body.get("code", ""))
        message = str(body.get("message") or "用户中心拒绝了请求")
        if code in ("OWNER_REQUIRED", "NOT_DATA_OWNER"):
            raise Forbidden(message, code=code)
        if code == "LAST_DATA_OWNER":
            raise Conflict(message, code=code)
        if r.status_code == 404:
            raise NotFound(message, code=code or "NOT_FOUND")
        if r.status_code < 500 and r.status_code not in (401, 403):
            raise Invalid(message, code=code or "INVALID")
        logger.warning("用户中心拒绝了开放接口调用：%s %s", r.status_code, r.text[:200])
        raise _unavailable()

    async def usable(self, subjects: Collection[str]) -> dict[str, SubjectModels]:
        found: dict[str, dict[str, Any]] = {}
        for ids in _batches(subjects):
            try:
                r = await self._call(
                    "POST",
                    "/open/v1/data-permissions/accessible/batch",
                    json={"data_codes": [DATA_CODE], "user_ids": ids, "min": "READ"},
                )
            except NotFound:
                break  # 编码还没登记：谁都没有权限
            found |= r["users"]
        return {uid: _subject_models(found.get(uid)) for uid in subjects}

    async def register(self, model: str, display_name: str, owner: str) -> None:
        try:
            await self._call(
                "POST",
                "/open/v1/data-permissions/batch",
                json={
                    "data_code": DATA_CODE,
                    "data_id": model,
                    "data_name": (display_name or model)[:100],
                    "grants": [
                        {"permission": "OWNER", "subject_type": "USER", "subject_id": owner}
                    ],
                },
            )
        except Forbidden:
            # OWNER_REQUIRED：这条数据已经有授权（之前登记过同名模型，又删掉重登）。沿用原来的授权
            logger.info("用户中心里已经登记过模型 %s，沿用原来的授权", model)
            await self.rename(model, display_name or model)

    async def rename(self, model: str, display_name: str) -> None:
        await self._call(
            "PATCH",
            "/open/v1/data-objects",
            json={"data_code": DATA_CODE, "data_id": model, "data_name": display_name[:100]},
        )

    async def remove(self, model: str) -> None:
        try:
            await self._call(
                "DELETE",
                "/open/v1/data-permissions",
                params={"data_code": DATA_CODE, "data_id": model},
            )
        except NotFound:
            return

    async def acl(self, models: Collection[str]) -> dict[str, list[dict[str, Any]]]:
        out: dict[str, list[dict[str, Any]]] = {}
        for ids in _batches(models):
            r = await self._call(
                "POST",
                "/open/v1/data-permissions/acl/batch",
                json={"data_code": DATA_CODE, "data_ids": ids},
            )
            out |= r["items"]
        return out

    async def grant(self, model: str, operator: str, grants: list[Grant]) -> None:
        await self._call(
            "POST",
            "/open/v1/data-permissions/batch",
            json={
                "data_code": DATA_CODE,
                "data_id": model,
                "operator_id": operator,
                "grants": [
                    {
                        "permission": g.level,
                        "subject_type": g.subject_type.upper(),
                        "subject_id": g.subject_id,
                        "include_sub": g.include_sub,
                    }
                    for g in grants
                ],
            },
        )

    async def revoke(self, acl_id: str, operator: str) -> None:
        await self._call(
            "DELETE", f"/open/v1/data-permissions/acl/{acl_id}", params={"operator_id": operator}
        )

    async def holders(self, model: str) -> list[dict[str, Any]]:
        try:
            return list(
                await self._call(
                    "GET",
                    "/open/v1/data-permissions/holders",
                    params={"data_code": DATA_CODE, "data_id": model, "min": "READ"},
                )
            )
        except NotFound:
            return []

    async def users(self, user_ids: Collection[str]) -> dict[str, dict[str, Any]]:
        out: dict[str, dict[str, Any]] = {}
        for ids in _batches(user_ids):
            rows = await self._call("POST", "/open/v1/users/batch", json={"ids": ids})
            out |= {str(u["id"]): u for u in rows}
        return out

    async def user_by_account(self, account: str) -> dict[str, Any] | None:
        try:
            return dict(await self._call("GET", f"/open/v1/users/by-account/{account}"))
        except NotFound:
            return None


def _subject_models(by_code: dict[str, Any] | None) -> SubjectModels:
    if by_code is None:
        return SubjectModels(frozenset())
    mine = by_code[DATA_CODE]
    level = LEVEL_RANK.get(str(mine["type_permission"]), 0)
    return SubjectModels(frozenset(mine["items"]), level >= LEVEL_RANK["READ"])


def subject_info(uid: str, user: dict[str, Any] | None) -> SubjectInfo | None:
    if user is None:
        return None
    return SubjectInfo(
        uid=uid,
        name=str(user.get("name") or user.get("account") or ""),
        active=user.get("status") == "active",
    )


class _TtlRows[T]:
    """按用户缓存一种结果：没过期的直接用，剩下的一次取回来。

    ★ 用户中心不可用时：上一次的结果不超过 stale_max_s 就继续用（告警），否则 Unavailable 往上抛。
    """

    def __init__(
        self, load: Callable[[Collection[str]], Awaitable[dict[str, T]]], ttl: float, stale: float
    ) -> None:
        self._load = load
        self._ttl = ttl
        self._stale = stale
        self._rows: dict[str, tuple[float, T]] = {}

    async def get(self, keys: Collection[str], *, fresh: bool) -> dict[str, T]:
        now = time.monotonic()

        def cached(max_age: float) -> dict[str, T]:
            return {
                k: row[1]
                for k in keys
                if (row := self._rows.get(k)) is not None and now - row[0] < max_age
            }

        out = {} if fresh else cached(self._ttl)
        missing = [k for k in keys if k not in out]
        if not missing:
            return out
        try:
            found = await self._load(missing)
        except Unavailable:
            old = cached(self._stale)
            if any(k not in old for k in missing):
                raise
            logger.warning("用户中心不可用，沿用之前的结果（%d 个用户）", len(missing))
            return out | {k: old[k] for k in missing}
        if self._ttl > 0 or self._stale > 0:
            if len(self._rows) > 50_000:
                self._rows.clear()
            self._rows |= {k: (now, v) for k, v in found.items()}
        return out | found

    def clear(self) -> None:
        self._rows.clear()


class SubjectsCache:
    """「用户 → 能用的私有模型」「用户 → 是谁」的短时缓存。"""

    def __init__(self, inner: Permissions, ttl_s: float, stale_max_s: float) -> None:
        self.inner = inner

        async def infos(uids: Collection[str]) -> dict[str, SubjectInfo | None]:
            users = await inner.users(uids)
            return {uid: subject_info(uid, users.get(uid)) for uid in uids}

        self._models = _TtlRows(inner.usable, ttl_s, stale_max_s)
        self._infos = _TtlRows(infos, ttl_s, stale_max_s)

    async def usable_many(
        self, subjects: Collection[str], *, fresh: bool = False
    ) -> dict[str, SubjectModels]:
        return await self._models.get(subjects, fresh=fresh)

    async def infos(
        self, subjects: Collection[str], *, fresh: bool = False
    ) -> dict[str, SubjectInfo | None]:
        """查不到的是 None。"""
        return await self._infos.get(subjects, fresh=fresh)

    async def usable(self, subject: str, *, fresh: bool = False) -> SubjectModels:
        return (await self.usable_many([subject], fresh=fresh))[subject]

    async def info(self, subject: str, *, fresh: bool = False) -> SubjectInfo | None:
        return (await self.infos([subject], fresh=fresh))[subject]

    def forget(self) -> None:
        """本进程里刚改过授权：立即生效（别的副本仍要等缓存过期）。"""
        self._models.clear()
