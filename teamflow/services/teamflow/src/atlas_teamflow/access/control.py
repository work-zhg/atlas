from __future__ import annotations

import time
from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any, TypedDict
from uuid import UUID

from atlas_notices import CatchUpReason, Notices, Signal
from atlas_tenancy import TenantScope
from atlas_ucclient import Level

from ..errors import Forbidden, NotFound, TFError, Unauthorized
from ..i18n import t
from ..notices import TEAM_CHANGED
from ..usercenter import MARKET_CODE, TEAM_CODE, UserCenter
from .policy import Action, ActionPolicy

__all__ = [
    "AccessControl",
    "AuthzCache",
    "AuthzSnapshot",
    "MarketLevel",
    "PeopleDirectory",
    "Principal",
    "VisibleTeams",
]


class MarketLevel(StrEnum):
    MAINTAIN = "maintain"
    VIEW = "view"


@dataclass(frozen=True)
class AuthzSnapshot:
    name: str = ""
    operations: frozenset[str] = frozenset()
    system_tenant: bool = False
    team_all: Level = Level.NONE
    market: Level = Level.NONE


@dataclass(frozen=True)
class Principal:
    uid: UUID
    tenant: UUID
    snapshot: AuthzSnapshot = field(default_factory=AuthzSnapshot)
    auth_uid: UUID | None = None

    @property
    def delegated(self) -> bool:
        return self.auth_uid is not None and self.auth_uid != self.uid

    def has(self, op: str) -> bool:
        return op in self.snapshot.operations


@dataclass(frozen=True)
class VisibleTeams:
    everywhere: Level
    granted: dict[UUID, Level] = field(default_factory=dict)

    @property
    def only(self) -> set[UUID] | None:
        return None if self.everywhere >= Level.READ else set(self.granted)

    def level(self, team_uuid: UUID) -> Level:
        return max(self.granted.get(team_uuid, Level.NONE), self.everywhere)


class _Ttl:
    def __init__(self, ttl: float) -> None:
        self.ttl = ttl
        self._rows: dict[Any, tuple[float, Any]] = {}

    def get(self, key: Any) -> Any:
        row = self._rows.get(key)
        if row is None or time.monotonic() - row[0] > self.ttl:
            return None
        return row[1]

    def put(self, key: Any, value: Any) -> None:
        if len(self._rows) > 20_000:
            self._rows.clear()
        self._rows[key] = (time.monotonic(), value)

    def drop(self, pred: Any) -> None:
        for key in [k for k in self._rows if pred(k)]:
            self._rows.pop(key, None)

    def clear(self) -> None:
        self._rows.clear()


class AuthzCache:
    def __init__(self, uc: UserCenter, *, ttl_seconds: float = 30.0) -> None:
        self.uc = uc
        self._snapshots = _Ttl(ttl_seconds)
        self._levels = _Ttl(ttl_seconds)
        self._system = _Ttl(300.0)

    async def get(self, uid: UUID, tenant: UUID) -> AuthzSnapshot:
        snapshot: AuthzSnapshot | None = self._snapshots.get((uid, tenant))
        if snapshot is None:
            snapshot = await self._snapshot(uid, tenant)
            self._snapshots.put((uid, tenant), snapshot)
        return snapshot

    async def team_level(self, uid: UUID, tenant: UUID, team_uuid: UUID) -> Level:
        key = (uid, tenant, team_uuid)
        level: Level | None = self._levels.get(key)
        if level is None:
            level = Level.of(await self.uc.data_level(TEAM_CODE, team_uuid, uid))
            self._levels.put(key, level)
        return level

    def drop_team(self, team_uuid: UUID) -> None:
        self._levels.drop(lambda k: k[2] == team_uuid)

    def follow(self, notices: Notices) -> None:
        async def changed(signal: Signal) -> None:
            for team_uuid in signal.uuids:
                self.drop_team(team_uuid)

        async def missed(_: CatchUpReason) -> None:
            self._levels.clear()

        notices.on(TEAM_CHANGED, changed, catch_up=missed)

    async def _snapshot(self, uid: UUID, tenant: UUID) -> AuthzSnapshot:
        with TenantScope.enter(tenant):
            return await self._snapshot_in_tenant(uid, tenant)

    async def _snapshot_in_tenant(self, uid: UUID, tenant: UUID) -> AuthzSnapshot:
        got = await self.uc.authz(uid)
        if got.disabled:
            raise Unauthorized("NOT_LOGGED_IN", t("common.accountDisabled"))
        if got.tenant is not None and got.tenant != tenant:
            raise Unauthorized("TENANT_MISMATCH", t("common.tenantMismatch"))
        if not got.can_access:
            raise Forbidden("NO_ACCESS", t("access.noAccess"))
        system = await self.is_system_tenant(tenant)
        levels = await self.uc.type_levels([TEAM_CODE, MARKET_CODE] if system else [TEAM_CODE], uid)
        return AuthzSnapshot(
            name=got.name,
            operations=got.operations,
            system_tenant=system,
            team_all=Level.of(levels[TEAM_CODE]),
            market=Level.of(levels.get(MARKET_CODE)),
        )

    async def is_system_tenant(self, tenant: UUID) -> bool:
        ids = self._system.get("ids")
        if ids is None:
            ids = {UUID(t["id"]) for t in await self.uc.tenants() if t.get("is_system")}
            self._system.put("ids", ids)
        return tenant in ids


class AccessControl:
    def __init__(self, uc: UserCenter, *, ttl_seconds: float = 30.0) -> None:
        self.uc = uc
        self.cache = AuthzCache(uc, ttl_seconds=ttl_seconds)

    async def principal(self, headers: Mapping[str, str]) -> Principal:
        try:
            uid = UUID((headers.get("x-uid") or "").strip())
        except ValueError as exc:
            raise Unauthorized("NOT_LOGGED_IN", t("common.signInFirst")) from exc
        try:
            tenant = UUID((headers.get("x-tenant-id") or "").strip())
        except ValueError as exc:
            raise Unauthorized("NO_TENANT", t("common.tenantHeaderMissing")) from exc
        auth = (headers.get("x-auth-uid") or "").strip()
        if auth and auth != str(uid):
            try:
                auth_uid = UUID(auth)
            except ValueError as exc:
                raise Unauthorized("NOT_LOGGED_IN", t("access.badUid")) from exc
            return Principal(uid, tenant, auth_uid=auth_uid)
        return Principal(uid, tenant, await self.cache.get(uid, tenant))

    async def team_level(self, p: Principal, team_uuid: UUID) -> Level:
        if p.snapshot.team_all >= Level.OWNER:
            return p.snapshot.team_all
        level = await self.cache.team_level(p.uid, p.tenant, team_uuid)
        return max(level, p.snapshot.team_all)

    async def visible_teams(self, p: Principal) -> VisibleTeams:
        if p.snapshot.team_all >= Level.OWNER:
            return VisibleTeams(p.snapshot.team_all)
        rows = await self.uc.accessible(TEAM_CODE, p.uid, "READ")
        return VisibleTeams(p.snapshot.team_all, {UUID(k): Level.of(v) for k, v in rows.items()})

    async def require(self, p: Principal, action: Action, team_uuid: UUID | None = None) -> None:
        operation, min_level = ActionPolicy.rule(action)
        if not p.has(operation):
            raise Forbidden(
                "PERMISSION_DENIED",
                t("access.noOperation", operation=operation),
                missing=[operation],
            )
        if min_level is None or team_uuid is None:
            return
        level = await self.team_level(p, team_uuid)
        if level >= min_level:
            return
        if level is Level.NONE:
            raise NotFound("TEAM_NOT_FOUND", t("team.missing"))
        need = {
            Level.OWNER: t("access.ownerOnly"),
            Level.WRITE: t("access.writerOnly"),
            Level.READ: t("access.memberOnly"),
        }
        raise Forbidden("TEAM_LEVEL_REQUIRED", need[min_level])

    def market_level(self, p: Principal) -> MarketLevel:
        if p.snapshot.system_tenant and p.snapshot.market >= Level.WRITE:
            return MarketLevel.MAINTAIN
        return MarketLevel.VIEW

    def require_market(self, p: Principal) -> None:
        if self.market_level(p) is not MarketLevel.MAINTAIN:
            raise Forbidden("MARKET_MAINTAIN_REQUIRED", t("access.marketOnly"))


class NameOut(TypedDict):
    id: str
    name: str
    account: str | None


class PeopleDirectory:
    def __init__(self, uc: UserCenter, *, ttl_seconds: float = 600.0) -> None:
        self.uc = uc
        self._cache = _Ttl(ttl_seconds)

    def remember(self, uid: UUID, name: str, account: str | None = None) -> None:
        self._cache.put(uid, {"id": str(uid), "name": name, "account": account})

    async def names(self, uids: list[UUID]) -> dict[str, NameOut]:
        out: dict[str, NameOut] = {}
        missing: list[UUID] = []
        for uid in dict.fromkeys(uids):
            hit = self._cache.get(uid)
            if hit is None:
                missing.append(uid)
            else:
                out[str(uid)] = hit
        try:
            rows = await self.uc.users_by_id(missing)
        except TFError:
            return out
        for u in rows:
            uid = UUID(str(u["id"]))
            self.remember(uid, str(u.get("name") or ""), u.get("account"))
            out[str(uid)] = self._cache.get(uid)
        return out
