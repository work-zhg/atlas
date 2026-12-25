from __future__ import annotations

import time
from collections.abc import Iterable
from dataclasses import dataclass
from enum import StrEnum
from uuid import UUID

from atlas_tenancy import TenantScope
from atlas_ucclient import UserInfo

from .usercenter import UserCenterGateway

__all__ = ["Member", "MemberDirectory", "MemberKind"]


class MemberKind(StrEnum):
    HUMAN = "human"
    DIGITAL = "digital"


@dataclass(frozen=True)
class Member:
    uid: str
    kind: MemberKind
    account: str
    name: str
    email: str | None = None
    dept: str | None = None
    owner_uid: str | None = None
    active: bool = True

    @property
    def is_digital(self) -> bool:
        return self.kind is MemberKind.DIGITAL


@dataclass(frozen=True)
class _Loaded:
    until: float
    members: dict[str, Member]
    depts: dict[str, str]


class MemberDirectory:
    def __init__(self, uc: UserCenterGateway, *, ttl: float) -> None:
        self._uc = uc
        self._ttl = ttl
        self._cache: dict[UUID, _Loaded] = {}

    def forget(self, tenant: UUID | None = None) -> None:
        if tenant is None:
            self._cache.clear()
        else:
            self._cache.pop(tenant, None)

    async def _load(self) -> _Loaded:
        tenant = TenantScope.require()
        hit = self._cache.get(tenant)
        if hit and hit.until > time.monotonic():
            return hit
        depts = {d["id"]: d["name"] for d in await self._uc.depts(tenant)}
        rows = await self._uc.users(tenant)
        members = {u["id"]: _member(u, depts) for u in rows}
        if len(self._cache) > 1000:
            self._cache.clear()
        loaded = _Loaded(time.monotonic() + self._ttl, members, depts)
        self._cache[tenant] = loaded
        return loaded

    async def members(self) -> list[Member]:
        return list((await self._load()).members.values())

    async def many(self, uids: Iterable[str]) -> dict[str, Member]:
        wanted = list(dict.fromkeys(uids))
        if not wanted:
            return {}
        loaded = await self._load()
        out = {u: loaded.members[u] for u in wanted if u in loaded.members}
        rest = [u for u in wanted if u not in out]
        if rest:
            for row in await self._uc.users_by_ids(TenantScope.require(), rest):
                m = _member(row, loaded.depts)
                out[m.uid] = m
        return out

    async def member(self, uid: str) -> Member | None:
        hit = (await self._load()).members.get(uid)
        if hit is not None:
            return hit
        row = await self._uc.user(uid, TenantScope.require())
        if row is None:
            return None
        dept = row["dept"]
        return Member(
            uid=str(row["id"]),
            kind=MemberKind(row.get("user_type") or "human"),
            account=str(row.get("account") or ""),
            name=str(row.get("name") or ""),
            email=row.get("email") or None,
            dept=dept["path"] if dept else None,
            owner_uid=row.get("owner_id") or None,
            active=row.get("status") == "active",
        )

    async def by_email(self, email: str) -> Member | None:
        want = email.strip().lower()
        for m in (await self._load()).members.values():
            if m.email and m.email.lower() == want:
                return m
        return None


def _member(row: UserInfo, depts: dict[str, str]) -> Member:
    dept_id = row.get("dept_id")
    return Member(
        uid=str(row["id"]),
        kind=MemberKind(row.get("user_type") or "human"),
        account=str(row.get("account") or ""),
        name=str(row.get("name") or ""),
        email=row.get("email") or None,
        dept=depts.get(str(dept_id)) if dept_id else None,
        owner_uid=row.get("owner_id") or None,
        active=row.get("status", "active") == "active",
    )
