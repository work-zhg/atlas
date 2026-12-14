"""授权快照与用户投影（权限设计 §4、§5；内网身份传递 §3、§6）。

★ 登录、会话 Cookie、CSRF 都在网关 + 用户中心；本服务只按请求头里的 uid / auth-uid 取授权快照。
★ 授权快照（操作码 / 菜单 / 能否访问）按用户进程内缓存 authz_snapshot_ttl_s；
  多副本时撤销经 Redis 广播（authz:invalidate），各实例清本地缓存；TTL 仍是兜底。
★ 角色不存库：来自用户中心快照（存一份就会出现「用户中心已收回、Atlas 还写着有」）。
★ 租户以用户中心快照里用户所属的租户为准（c4-model/agent/dynamic/dynamic-tenant-context.html）：
  请求头写了 X-Tenant-Id 却对不上 → 401；没写的（漏带的内部调用方）照样能定下租户。定下后进入
  这个租户的上下文：本请求之后的查询、写入、出站请求都属于它。
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import time
from collections.abc import Callable, Coroutine
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from atlas_tenancy import TenantScope, parse_tenant
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import Settings
from ..db.models import AppUser
from ..db.session import fetch_one, get_sessionmaker
from ..errors import Forbidden, Unauthorized
from ..outbound import current_identity
from .principal import Principal
from .uc import UCClient, UCError

__all__ = [
    "AuthService",
    "data_level_cache",
    "listen_invalidations",
    "snapshot_cache",
]

log = logging.getLogger("atlas_agent.auth")


#: 最近访问时间：最多这么久写一次库，避免每个请求都写
_TOUCH_EVERY = timedelta(minutes=10)


def _now() -> datetime:
    return datetime.now(UTC)


class _SnapshotCache:
    """用户 id → (过期时刻, 快照)。进程内；多实例各自缓存，最长滞后一个 TTL。"""

    def __init__(self) -> None:
        self._rows: dict[UUID, tuple[float, dict[str, Any]]] = {}

    def get(self, user_id: UUID) -> dict[str, Any] | None:
        row = self._rows.get(user_id)
        if row is None or row[0] < time.monotonic():
            return None
        return row[1]

    def put(self, user_id: UUID, snap: dict[str, Any], ttl: float) -> None:
        self._rows[user_id] = (time.monotonic() + ttl, snap)

    def drop(self, user_id: UUID) -> None:
        self._rows.pop(user_id, None)

    def clear(self) -> None:
        self._rows.clear()


snapshot_cache = _SnapshotCache()
#: 数据编码级授权（数据权限领域，与上面的角色快照分开）：用户 id → {数据编码: 级别}
data_level_cache = _SnapshotCache()

#: 授权快照失效的广播频道（横向扩展设计 §7.3）。消息体 = 用户 id
AUTHZ_INVALIDATE_CHANNEL = "authz:invalidate"


async def listen_invalidations(settings: Settings) -> None:
    """常驻：订阅失效广播，清本进程的快照缓存。由 lifespan 起停，断了退避重连。"""
    from ..redisx import make_redis

    delay = 1.0
    while True:
        redis = make_redis(settings)
        try:
            pubsub = redis.pubsub()
            await pubsub.subscribe(AUTHZ_INVALIDATE_CHANNEL)
            delay = 1.0
            async for message in pubsub.listen():
                if message.get("type") != "message":
                    continue
                with contextlib.suppress(ValueError):
                    uid = UUID(str(message.get("data")))
                    snapshot_cache.drop(uid)
                    data_level_cache.drop(uid)
        except asyncio.CancelledError:
            raise
        except Exception:
            log.warning("授权失效订阅断开，%.0fs 后重连", delay, exc_info=True)
        finally:
            with contextlib.suppress(Exception):
                await redis.aclose()
        await asyncio.sleep(delay)
        delay = min(delay * 2, 30.0)


class AuthService:
    def __init__(self, session: AsyncSession, settings: Settings, uc: UCClient | None) -> None:
        self.session = session
        self.settings = settings
        self.uc = uc

    def _uc(self) -> UCClient:
        if self.uc is None:
            raise UCError("uc_not_configured", "未接入用户中心", 503)
        return self.uc

    # ───────────────────────────── 用户投影

    async def upsert_user(self, info: dict[str, Any]) -> AppUser:
        """按用户中心资料登记 / 同步投影（id = 用户中心用户 id）。

        ★ 另一个实例可能同时在插同一个人：插入放在保存点里，撞了唯一约束就改成更新。
        """
        uid = UUID(str(info["id"]))
        dept = info.get("dept") or {}
        fields = {
            "name": info.get("name") or info.get("account") or str(uid),
            "external_id": str(uid),
            "account": info.get("account"),
            "email": info.get("email"),
            "dept_id": str(dept["id"]) if dept.get("id") else info.get("dept_id"),
            "dept_name": dept.get("path"),
            "status": "active" if info.get("status", "active") == "active" else "disabled",
            "updated_at": _now(),
            # 快照没命中才来这里，说明他正在用：顺带记上，免得紧接着的请求各自再写一遍
            "last_seen_at": _now(),
        }
        user = await fetch_one(self.session, AppUser, AppUser.user_uuid == uid)
        if user is None:
            try:
                async with self.session.begin_nested():
                    user = AppUser(user_uuid=uid, **fields)
                    self.session.add(user)
                return user
            except IntegrityError:
                user = await fetch_one(self.session, AppUser, AppUser.user_uuid == uid)
                if user is None:
                    raise
        for k, v in fields.items():
            setattr(user, k, v)
        await self.session.flush()
        return user

    # ───────────────────────────── 请求主体

    async def resolve(
        self, uid: UUID, auth_uid: UUID, *, caller_app: str, tenant_id: str | None
    ) -> Principal:
        """请求头身份 → 主体。操作码、数据编码级授权按 auth_uid（按谁的权限判）取。

        返回前已进入用户所属租户的上下文。
        """
        snap = await self._snapshot(auth_uid)
        tenant: UUID = snap["tenant"]
        claimed = parse_tenant(tenant_id)
        if tenant_id and claimed != tenant:
            raise Unauthorized("请求上的租户和用户所属的租户不一致")
        TenantScope.bind(tenant)
        if snap.get("disabled"):
            raise Unauthorized("账号已停用")
        if not snap.get("can_access"):
            raise Forbidden("没有使用 Atlas 的权限，请联系管理员在用户中心授权")
        user = await fetch_one(self.session, AppUser, AppUser.user_uuid == uid)
        if user is not None and (
            user.last_seen_at is None or _now() - user.last_seen_at > _TOUCH_EVERY
        ):
            user.last_seen_at = _now()
        return Principal(
            uid=uid,
            auth_uid=auth_uid,
            caller_app=caller_app,
            tenant_id=str(tenant),
            name=user.name if user is not None else "",
            operations=frozenset(snap.get("permissions") or []),
            menus=tuple(snap.get("menus") or []),
            data_levels=await self._data_levels(auth_uid),
        )

    async def _snapshot(self, user_id: UUID) -> dict[str, Any]:
        """用户中心授权快照（缓存）；顺带按用户中心资料刷新本地投影（名字、部门、状态）。"""
        snap = snapshot_cache.get(user_id)
        if snap is not None:
            return snap
        return await _single_flight(("authz", user_id), lambda: self._load_snapshot(user_id))

    async def _load_snapshot(self, user_id: UUID) -> dict[str, Any]:
        uc = self._uc()
        try:
            snap = dict(await uc.authz(user_id))
        except UCError as exc:
            if exc.status_code == 404:  # 用户中心在请求上写的租户里找不到这个人
                raise Unauthorized("用户不存在，或不在这个租户里") from exc
            raise
        tenant = parse_tenant((snap.get("user") or {}).get("tenant_id"))
        if tenant is None:
            raise Unauthorized("用户中心没有给出用户所属的租户")
        snap["tenant"] = tenant
        TenantScope.bind(tenant)  # 下面写的本地投影 app_user 是租户表
        try:
            info = await uc.user(user_id)
        except UCError as exc:
            if exc.status_code != 404:
                raise
            snap["disabled"] = True
        else:
            # ★ 投影用自己的短事务、立刻提交：不在请求事务里占着这一行的锁，
            #   同一个人同时到的其它请求（等在 _single_flight 上）接着就能读到
            async with get_sessionmaker()() as session:
                user = await AuthService(session, self.settings, uc).upsert_user(info)
                snap["disabled"] = user.status != "active"
                await session.commit()
        snapshot_cache.put(user_id, snap, self.settings.authz_snapshot_ttl_s)
        return snap

    async def _data_levels(self, user_id: UUID) -> dict[str, str]:
        """用户对 Atlas 各数据编码下全部数据的级别（用户中心的数据编码级授权）。

        ★ 取不到时按无（NONE）处理且不缓存：它只放大权限（看 / 管全部），缺了只是退回
          按单条数据判定，不该让请求失败。
        """
        cached = data_level_cache.get(user_id)
        if cached is not None:
            return cached
        return await _single_flight(("levels", user_id), lambda: self._load_data_levels(user_id))

    async def _load_data_levels(self, user_id: UUID) -> dict[str, str]:
        from .catalog import DATA_TYPE_CODES

        uc = self._uc()
        levels: dict[str, str] = {}
        try:
            for code in DATA_TYPE_CODES:
                levels[code] = str((await uc.data_type_level(user_id, code)).get("permission"))
        except UCError:
            log.warning("取数据编码级授权失败，按无处理 user=%s", user_id, exc_info=True)
            return {}
        data_level_cache.put(user_id, levels, self.settings.authz_snapshot_ttl_s)
        return levels


#: 进行中的用户中心查询：(种类, 用户 id, 请求上写的租户) → 任务
_inflight: dict[tuple[str, UUID, str | None], asyncio.Task[Any]] = {}


async def _single_flight[T](key: tuple[str, UUID], load: Callable[[], Coroutine[Any, Any, T]]) -> T:
    """同一用户同时未命中缓存时只查一次（单飞）。

    新员工第一次打开首页会同时发 6 个请求：各自调用户中心、各自插投影，互相撞唯一约束回 500，
    登录高峰时还把用户中心的压力放大 6 倍。

    ★ 请求上写的租户也进键：它跟着出站请求头去用户中心，写错的请求不能拿到别人的结果。
    ★ shield：先到的请求断开（被取消）时，查询照样做完，同时在等的其它请求不受连累。
    """
    ident = current_identity()
    full = (*key, ident.tenant_id if ident else None)
    task = _inflight.get(full)
    if task is None:
        task = asyncio.create_task(load())
        _inflight[full] = task

        def _done(t: asyncio.Task[Any]) -> None:
            _inflight.pop(full, None)
            if not t.cancelled():
                t.exception()  # 取走：等它的请求都已断开时，不报「异常没人取」

        task.add_done_callback(_done)
    return await asyncio.shield(task)
