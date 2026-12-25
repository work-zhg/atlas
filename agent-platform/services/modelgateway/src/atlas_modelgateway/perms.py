from __future__ import annotations

import logging
import time
from collections.abc import Awaitable, Callable, Collection
from dataclasses import dataclass
from typing import Protocol

from atlas_ucclient import (
    Accessible,
    Grant,
    GrantInfo,
    UserCenterClient,
    UserDetail,
    UserInfo,
)

from .errors import Forbidden, Unavailable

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

DATA_CODE = "Model"
LEVEL_RANK = {"NONE": 0, "READ": 1, "WRITE": 2, "OWNER": 3}


@dataclass(frozen=True)
class SubjectModels:
    names: frozenset[str]
    all_models: bool = False

    def allows(self, model: str) -> bool:
        return self.all_models or model in self.names


@dataclass(frozen=True)
class SubjectInfo:
    uid: str
    name: str
    active: bool


class Permissions(Protocol):
    async def usable(self, subjects: Collection[str]) -> dict[str, SubjectModels]: ...

    async def register(self, model: str, display_name: str, owner: str) -> None: ...

    async def rename(self, model: str, display_name: str) -> None: ...

    async def remove(self, model: str) -> None: ...

    async def acl(self, models: Collection[str]) -> dict[str, list[GrantInfo]]: ...

    async def grant(self, model: str, operator: str, grants: list[Grant]) -> None: ...

    async def revoke(self, acl_id: str, operator: str) -> None: ...

    async def users(self, user_ids: Collection[str]) -> dict[str, UserInfo]: ...

    async def user_by_account(self, account: str) -> UserDetail | None: ...


class UCPermissions:
    def __init__(self, client: UserCenterClient) -> None:
        self._client = client

    async def usable(self, subjects: Collection[str]) -> dict[str, SubjectModels]:
        found = await self._client.accessible([DATA_CODE], subjects)
        return {uid: _subject_models(found.get(uid)) for uid in subjects}

    async def register(self, model: str, display_name: str, owner: str) -> None:
        try:
            await self._client.register(DATA_CODE, model, display_name or model, owner)
        except Forbidden as exc:
            if exc.code != "OWNER_REQUIRED":
                raise
            logger.info("用户中心里已经登记过模型 %s，沿用原来的授权", model)
            await self.rename(model, display_name or model)

    async def rename(self, model: str, display_name: str) -> None:
        await self._client.rename(DATA_CODE, model, display_name)

    async def remove(self, model: str) -> None:
        await self._client.drop(DATA_CODE, [model])

    async def acl(self, models: Collection[str]) -> dict[str, list[GrantInfo]]:
        return await self._client.acl(DATA_CODE, models)

    async def grant(self, model: str, operator: str, grants: list[Grant]) -> None:
        await self._client.write(DATA_CODE, {model: grants}, operator=operator)

    async def revoke(self, acl_id: str, operator: str) -> None:
        await self._client.revoke(acl_id, operator)

    async def users(self, user_ids: Collection[str]) -> dict[str, UserInfo]:
        return await self._client.users(user_ids)

    async def user_by_account(self, account: str) -> UserDetail | None:
        return await self._client.user_by_account(account)


def _subject_models(by_code: dict[str, Accessible] | None) -> SubjectModels:
    if by_code is None:
        return SubjectModels(frozenset())
    mine = by_code[DATA_CODE]
    level = LEVEL_RANK.get(mine.type_level, 0)
    return SubjectModels(frozenset(mine.items), level >= LEVEL_RANK["READ"])


def subject_info(uid: str, user: UserInfo | None) -> SubjectInfo | None:
    if user is None:
        return None
    return SubjectInfo(
        uid=uid,
        name=user["name"] or user["account"],
        active=user["status"] == "active",
    )


class _TtlRows[T]:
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
        return await self._infos.get(subjects, fresh=fresh)

    async def usable(self, subject: str, *, fresh: bool = False) -> SubjectModels:
        return (await self.usable_many([subject], fresh=fresh))[subject]

    async def info(self, subject: str, *, fresh: bool = False) -> SubjectInfo | None:
        return (await self.infos([subject], fresh=fresh))[subject]

    def forget(self) -> None:
        self._models.clear()
