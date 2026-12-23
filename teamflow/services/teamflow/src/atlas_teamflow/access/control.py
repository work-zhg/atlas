"""AccessControl：这个请求是谁、在哪个租户、能不能做这件事。

    认人        网关写的 X-Uid、X-Tenant-Id；没有就 401。授权快照（操作码、是否系统租户、
                「全部团队」                级别、「流程市场」级别）按（人，租户）缓存 30 秒。
    判动作      操作码（系统角色）∧ 团队有效级别（团队数据权限）。新建团队只判操作码。
    流程市场    系统租户 ∧ 「流程市场」编码级读写 = 维护；其余能登录的人只看。

★ 系统角色（用户中心里给人授的「团队管理员」「团队成员」）和模板角色（产品、开发……，项目里
  分配给人）是两回事：后者是某条流程里的事实，由流程运行判，不在这里。
★ 不知道租户状态：租户停用、到期后用户中心在授权上返回无权限。
"""

from __future__ import annotations

import time
from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import Enum
from typing import Any
from uuid import UUID

from atlas_notices import CatchUpReason, Notices, Signal
from atlas_tenancy import TenantScope

from ..errors import Forbidden, NotFound, TFError, Unauthorized
from ..notices import TEAM_CHANGED
from ..usercenter import MARKET_CODE, TEAM_CODE, UserCenter
from .policy import Action, ActionPolicy, TeamLevel

__all__ = [
    "AccessControl",
    "AuthzCache",
    "AuthzSnapshot",
    "MarketLevel",
    "PeopleDirectory",
    "Principal",
    "VisibleTeams",
]


class MarketLevel(Enum):
    MAINTAIN = "maintain"
    VIEW = "view"


@dataclass(frozen=True)
class AuthzSnapshot:
    """用户中心给的一个人在一个租户里的授权。租户停用后这里全是无权限。

    单个团队的级别不在这里：团队可能很多，用到哪个再问哪个（AccessControl.team_level，另缓存）。
    """

    name: str = ""
    operations: frozenset[str] = frozenset()
    menus: tuple[Any, ...] = ()
    system_tenant: bool = False
    #: 「全部团队」编码级授权的级别
    team_all: TeamLevel = TeamLevel.NONE
    #: 「流程市场」编码级授权的级别（只在系统租户里取）
    market: TeamLevel = TeamLevel.NONE


@dataclass(frozen=True)
class Principal:
    """一次请求里的调用人。领域方法只收其中的 uid。

    auth_uid 是按谁判（X-Auth-Uid，没有就等于 uid）。不等于 uid = 按别人判：MCP 网关转来的数字员工
    调用（auth_uid 是数字员工、uid 是使用者）。数字员工不是团队成员，这种调用没有操作码，人的接口
    判不过；表单接口另认「节点里的数字员工」（api/flow.py）。
    """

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
    """这个人能看哪些团队、各是什么级别。一次取好，列团队时逐行只查内存。"""

    #: 「全部团队」的级别
    everywhere: TeamLevel
    #: 有单条授权的团队 → 级别
    granted: dict[UUID, TeamLevel] = field(default_factory=dict)

    @property
    def only(self) -> set[UUID] | None:
        """列哪些：有「全部团队」级别的是 None（不限）。"""
        return None if self.everywhere.at_least(TeamLevel.READ) else set(self.granted)

    def level(self, team_uuid: UUID) -> TeamLevel:
        return TeamLevel.effective(self.granted.get(team_uuid, TeamLevel.NONE), self.everywhere)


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
    """进程内缓存：授权快照按（人，租户）、团队级别按（人，租户，团队），各存 30 秒，
    过期才问用户中心。
    收到「团队级别变了」的广播就作废这个团队的级别。"""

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

    async def team_level(self, uid: UUID, tenant: UUID, team_uuid: UUID) -> TeamLevel:
        key = (uid, tenant, team_uuid)
        level: TeamLevel | None = self._levels.get(key)
        if level is None:
            level = TeamLevel.parse(await self.uc.data_level(TEAM_CODE, team_uuid, uid))
            self._levels.put(key, level)
        return level

    def drop_team(self, team_uuid: UUID) -> None:
        """团队成员、级别变了：作废这个团队的级别缓存。"""
        self._levels.drop(lambda k: k[2] == team_uuid)

    def follow(self, notices: Notices) -> None:
        """别的副本改了团队成员，这里马上不用旧的级别；可能漏了通知就全清。"""

        async def changed(signal: Signal) -> None:
            for team_uuid in signal.uuids:
                self.drop_team(team_uuid)

        async def missed(_: CatchUpReason) -> None:
            self._levels.clear()

        notices.on(TEAM_CHANGED, changed, catch_up=missed)

    async def _snapshot(self, uid: UUID, tenant: UUID) -> AuthzSnapshot:
        # ★ 这时请求还没进入租户（要先核对完身份）：查用户中心要带上请求头里的租户，否则它不认
        with TenantScope.enter(tenant):
            return await self._snapshot_in_tenant(uid, tenant)

    async def _snapshot_in_tenant(self, uid: UUID, tenant: UUID) -> AuthzSnapshot:
        got = await self.uc.authz(uid)
        user = got.get("user") or {}
        if user.get("status") == "disabled":
            raise Unauthorized("NOT_LOGGED_IN", "账号已停用")
        if user.get("tenant_id") and UUID(str(user["tenant_id"])) != tenant:
            raise Unauthorized("TENANT_MISMATCH", "请求头里的租户和用户所属的不一致")
        if not got.get("can_access"):
            raise Forbidden("NO_ACCESS", "你没有访问 AI TeamFlow 的权限，请联系管理员")
        system = await self.is_system_tenant(tenant)
        # 「流程市场」只在系统租户里取
        levels = await self.uc.type_levels([TEAM_CODE, MARKET_CODE] if system else [TEAM_CODE], uid)
        return AuthzSnapshot(
            name=str(user.get("name") or ""),
            operations=frozenset(got.get("permissions") or []),
            menus=tuple(got.get("menus") or []),
            system_tenant=system,
            team_all=TeamLevel.parse(levels[TEAM_CODE]),
            market=TeamLevel.parse(levels.get(MARKET_CODE, "NONE")),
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

    # ───────────────────────────── 认人

    async def principal(self, headers: Mapping[str, str]) -> Principal:
        try:
            uid = UUID((headers.get("x-uid") or "").strip())
        except ValueError as exc:
            raise Unauthorized("NOT_LOGGED_IN", "请先登录") from exc
        try:
            tenant = UUID((headers.get("x-tenant-id") or "").strip())
        except ValueError as exc:
            raise Unauthorized("NO_TENANT", "缺少租户（X-Tenant-Id）") from exc
        auth = (headers.get("x-auth-uid") or "").strip()
        if auth and auth != str(uid):
            try:
                auth_uid = UUID(auth)
            except ValueError as exc:
                raise Unauthorized("NOT_LOGGED_IN", "X-Auth-Uid 不对") from exc
            # 按别人判（数字员工）：权限按它判，它不是团队成员，不取授权快照、没有操作码
            return Principal(uid, tenant, auth_uid=auth_uid)
        return Principal(uid, tenant, await self.cache.get(uid, tenant))

    # ───────────────────────────── 团队级别

    async def team_level(self, p: Principal, team_uuid: UUID) -> TeamLevel:
        """有效级别 = 单条授权和「全部团队」里高的（用户中心的 check 已经合在一起）。"""
        if p.snapshot.team_all.at_least(TeamLevel.OWNER):
            return p.snapshot.team_all
        level = await self.cache.team_level(p.uid, p.tenant, team_uuid)
        return TeamLevel.effective(level, p.snapshot.team_all)

    async def visible_teams(self, p: Principal) -> VisibleTeams:
        if p.snapshot.team_all.at_least(TeamLevel.OWNER):
            return VisibleTeams(p.snapshot.team_all)
        rows = await self.uc.accessible(TEAM_CODE, p.uid, "READ")
        return VisibleTeams(
            p.snapshot.team_all, {UUID(k): TeamLevel.parse(v) for k, v in rows.items()}
        )

    # ───────────────────────────── 判动作

    async def require(self, p: Principal, action: Action, team_uuid: UUID | None = None) -> None:
        operation, min_level = ActionPolicy.rule(action)
        if not p.has(operation):
            raise Forbidden("PERMISSION_DENIED", f"缺少操作权限：{operation}", missing=[operation])
        if min_level is None or team_uuid is None:
            return
        level = await self.team_level(p, team_uuid)
        if level.at_least(min_level):
            return
        if level is TeamLevel.NONE:
            # 看不到这个团队：和不存在一样
            raise NotFound("TEAM_NOT_FOUND", "团队不存在")
        need = {"OWNER": "团队管理员", "WRITE": "团队的读写成员", "READ": "团队成员"}
        raise Forbidden("TEAM_LEVEL_REQUIRED", f"只有{need[min_level]}可以做这件事")

    def market_level(self, p: Principal) -> MarketLevel:
        if p.snapshot.system_tenant and p.snapshot.market.at_least(TeamLevel.WRITE):
            return MarketLevel.MAINTAIN
        return MarketLevel.VIEW

    def require_market(self, p: Principal) -> None:
        if self.market_level(p) is not MarketLevel.MAINTAIN:
            raise Forbidden("MARKET_MAINTAIN_REQUIRED", "只有运营管理员可以维护流程市场")


class PeopleDirectory:
    """人的名字：流程、评审、成员列表只存 uid，显示时按 uid 向用户中心取，进程内缓存 10 分钟。"""

    def __init__(self, uc: UserCenter, *, ttl_seconds: float = 600.0) -> None:
        self.uc = uc
        self._cache = _Ttl(ttl_seconds)

    def remember(self, uid: UUID, name: str, account: str | None = None) -> None:
        self._cache.put(uid, {"id": str(uid), "name": name, "account": account})

    async def names(self, uids: list[UUID]) -> dict[str, dict[str, Any]]:
        """{uid: {id, name, account}}；没缓存的一次问完，查不到的不在结果里。"""
        out: dict[str, dict[str, Any]] = {}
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
            # 名字只是给人看的：用户中心不可用时先给缓存里有的，页面上缺的显示编号
            return out
        for u in rows:
            uid = UUID(str(u["id"]))
            self.remember(uid, str(u.get("name") or ""), u.get("account"))
            out[str(uid)] = self._cache.get(uid)
        return out
