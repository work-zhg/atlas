"""MemberDirectory：成员目录（c4-model/coderepo/code-access.html 的 MemberDirectory、Member）。

本租户的人和数字员工，来自用户中心，按租户缓存 5 分钟（这是本系统除授权快照外唯一的缓存；
实例上的数据一律不缓存）。账号领域按邮箱给实例账号找候选、各页面按它显示名字，都读这里。

★ 列表只有未停用的人；关联过账号、后来在用户中心停用（离职）的人，按 uid 单独查，显示「已离职」。
★ 数字员工没有邮箱，有所有者（owner_uid）；不参与邮箱匹配。
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from enum import StrEnum
from typing import Any
from uuid import UUID

from atlas_tenancy import TenantScope

from .usercenter import UserCenterGateway

__all__ = ["Member", "MemberDirectory", "MemberKind"]


class MemberKind(StrEnum):
    HUMAN = "human"
    DIGITAL = "digital"


@dataclass(frozen=True)
class Member:
    """平台成员：人或数字员工。人有邮箱、部门；数字员工没有邮箱，有所有者。"""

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


class MemberDirectory:
    def __init__(self, uc: UserCenterGateway, *, ttl: float) -> None:
        self._uc = uc
        self._ttl = ttl
        self._cache: dict[UUID, tuple[float, dict[str, Member]]] = {}

    def forget(self, tenant: UUID | None = None) -> None:
        if tenant is None:
            self._cache.clear()
        else:
            self._cache.pop(tenant, None)

    async def _load(self) -> dict[str, Member]:
        tenant = TenantScope.require()
        hit = self._cache.get(tenant)
        if hit and hit[0] > time.monotonic():
            return hit[1]
        depts = {str(d["id"]): str(d.get("name") or "") for d in await self._uc.depts(tenant)}
        rows = await self._uc.users(tenant)
        members = {str(u["id"]): _member(u, depts) for u in rows}
        if len(self._cache) > 1000:
            self._cache.clear()
        self._cache[tenant] = (time.monotonic() + self._ttl, members)
        return members

    async def members(self) -> list[Member]:
        """本租户未停用的人和数字员工。"""
        return list((await self._load()).values())

    async def member(self, uid: str) -> Member | None:
        """含已停用的：不在列表里就按 uid 单独查一次（离职的人）。"""
        hit = (await self._load()).get(uid)
        if hit is not None:
            return hit
        row = await self._uc.user(uid, TenantScope.require())
        if row is None:
            return None
        dept = row.get("dept") or {}
        return Member(
            uid=str(row["id"]),
            kind=MemberKind(row.get("user_type") or "human"),
            account=str(row.get("account") or ""),
            name=str(row.get("name") or ""),
            email=row.get("email") or None,
            dept=str(dept.get("path") or "") or None,
            owner_uid=row.get("owner_id") or None,
            active=row.get("status") == "active",
        )

    async def by_email(self, email: str) -> Member | None:
        want = email.strip().lower()
        for m in (await self._load()).values():
            if m.email and m.email.lower() == want:
                return m
        return None


def _member(row: dict[str, Any], depts: dict[str, str]) -> Member:
    dept_id = row.get("dept_id")
    return Member(
        uid=str(row["id"]),
        kind=MemberKind(row.get("user_type") or "human"),
        account=str(row.get("account") or ""),
        name=str(row.get("name") or ""),
        email=row.get("email") or None,
        dept=depts.get(str(dept_id)) if dept_id else None,
        owner_uid=row.get("owner_id") or None,
        active=True,
    )
