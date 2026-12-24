"""授权快照与用户投影（权限设计 §4、§5；内网身份传递 §3、§6）。

★ 登录、会话 Cookie、CSRF 都在网关 + 用户中心；本服务只按请求头里的 uid / auth-uid 取授权快照。
★ 授权快照（操作码 / 菜单 / 能否访问）按用户进程内缓存 authz_snapshot_ttl_s。授权在用户中心改，
  它不发通知：收回权限、停用账号最晚这么久后在每个副本上生效。
★ 角色不存库：来自用户中心快照（存一份就会出现「用户中心已收回、Atlas 还写着有」）。
★ 租户以用户中心快照里用户所属的租户为准（c4-model/agent/dynamic/dynamic-tenant-context.html）：
  请求头写了 X-Tenant-Id 却对不上 → 401；没写的（漏带的内部调用方）照样能定下租户。定下后进入
  这个租户的上下文：本请求之后的查询、写入、出站请求都属于它。
"""

from __future__ import annotations

import logging
from dataclasses import replace
from datetime import timedelta
from typing import Any
from uuid import UUID

from atlas_base import utcnow
from atlas_tenancy import TenantScope, parse_tenant
from atlas_ucclient import AuthzSnapshot, BatchCache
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
    "snapshot_cache",
]

log = logging.getLogger("atlas_agent.auth")


#: 最近访问时间：最多这么久写一次库，避免每个请求都写
_TOUCH_EVERY = timedelta(minutes=10)


#: (用户 id, 请求上写的租户)。★ 租户也进键：它跟着出站请求头去用户中心，写错的请求不能拿到
#: 别人的结果
type _Key = tuple[UUID, str | None]

#: 授权快照。进程内；多实例各自缓存，最长滞后一个 TTL。
#: ★ 同一个人同时没命中时只查一次：新员工第一次打开首页会同时发 6 个请求，各自调用户中心、
#:   各自插投影，会互相撞唯一约束回 500，登录高峰时还把用户中心的压力放大 6 倍
snapshot_cache: BatchCache[_Key, AuthzSnapshot] = BatchCache()
#: 数据编码级授权（数据权限领域，与上面的角色快照分开）→ {数据编码: 级别}
data_level_cache: BatchCache[_Key, dict[str, str]] = BatchCache()


def _key(user_id: UUID) -> _Key:
    ident = current_identity()
    return user_id, ident.tenant_id if ident else None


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
            "updated_at": utcnow(),
            # 快照没命中才来这里，说明他正在用：顺带记上，免得紧接着的请求各自再写一遍
            "last_seen_at": utcnow(),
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
        tenant = snap.tenant
        if tenant is None:
            raise Unauthorized("用户中心没有给出用户所属的租户")
        claimed = parse_tenant(tenant_id)
        if tenant_id and claimed != tenant:
            raise Unauthorized("请求上的租户和用户所属的租户不一致")
        TenantScope.bind(tenant)
        if snap.disabled:
            raise Unauthorized("账号已停用")
        if not snap.can_access:
            raise Forbidden("没有使用 Atlas 的权限，请联系管理员在用户中心授权")
        user = await fetch_one(self.session, AppUser, AppUser.user_uuid == uid)
        if user is not None and (
            user.last_seen_at is None or utcnow() - user.last_seen_at > _TOUCH_EVERY
        ):
            user.last_seen_at = utcnow()
        return Principal(
            uid=uid,
            auth_uid=auth_uid,
            caller_app=caller_app,
            tenant_id=str(tenant),
            name=user.name if user is not None else "",
            operations=snap.operations,
            menus=snap.menus,
            data_levels=await self._data_levels(auth_uid),
        )

    async def _snapshot(self, user_id: UUID) -> AuthzSnapshot:
        """用户中心授权快照（缓存）；顺带按用户中心资料刷新本地投影（名字、部门、状态）。"""
        return await snapshot_cache.get(
            _key(user_id),
            self.settings.authz_snapshot_ttl_s,
            lambda: self._load_snapshot(user_id),
        )

    async def _load_snapshot(self, user_id: UUID) -> AuthzSnapshot:
        uc = self._uc()
        try:
            snap = await uc.authz(user_id)
        except UCError as exc:
            if exc.status_code == 404:  # 用户中心在请求上写的租户里找不到这个人
                raise Unauthorized("用户不存在，或不在这个租户里") from exc
            raise
        if snap.tenant is None:
            raise Unauthorized("用户中心没有给出用户所属的租户")
        TenantScope.bind(snap.tenant)  # 下面写的本地投影 app_user 是租户表
        info = await uc.user(user_id)
        if info is None:
            return replace(snap, status="disabled")
        # ★ 投影用自己的短事务、立刻提交：不在请求事务里占着这一行的锁，
        #   同一个人同时到的其它请求（等着同一次查询的）接着就能读到
        async with get_sessionmaker()() as session:
            user = await AuthService(session, self.settings, uc).upsert_user(info)
            status = user.status
            await session.commit()
        return replace(snap, status=status)

    async def _data_levels(self, user_id: UUID) -> dict[str, str]:
        """用户对 Atlas 各数据编码下全部数据的级别（用户中心的数据编码级授权）。

        ★ 取不到时按无（NONE）处理且不缓存：它只放大权限（看 / 管全部），缺了只是退回
          按单条数据判定，不该让请求失败。
        """
        from .catalog import DATA_TYPE_CODES

        try:
            return await data_level_cache.get(
                _key(user_id),
                self.settings.authz_snapshot_ttl_s,
                lambda: self._uc().data_type_levels(user_id, DATA_TYPE_CODES),
            )
        except UCError:
            log.warning("取数据编码级授权失败，按无处理 user=%s", user_id, exc_info=True)
            return {}
