"""配置变了要告诉网关：改账号、模型、线路、Key、授权的事务提交后，加配置版本号、发跨副本通知。

    notify.mark(session, ...)   服务里改配置时标记（哪个企业的配置、哪几把 Key）
    await notify.flush(session) 会话提交之后调用（db/session.get_session 里）

★ 提交之后才加、才发：网关收到通知或看到新版本号去重新加载时，读到的一定是提交后的数据。
★ 先加版本号再发通知：反过来的话，网关收到通知去看版本号，看到的还是旧的，等于没通知。
★ 按租户隔离：租户 A 改账号/模型/线路只递增租户 A 的版本号，别的租户不重拉、不重解密。
★ 网关状态没配（本机、测试）就什么都不做；网关按时间兜底重新加载。
"""

from __future__ import annotations

import logging
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any
from uuid import UUID

from atlas_notices import Notices
from atlas_tenancy import TenantScope
from sqlalchemy.ext.asyncio import AsyncSession

from .shared.notices import CONFIG_CHANGED, KEYS_CHANGED
from .shared.sync import VersionWatch

__all__ = ["connect", "flush", "mark"]

logger = logging.getLogger(__name__)

_redis: Any | None = None
_notices: Notices | None = None
_KEY = "config_changed"


@dataclass
class _PendingChange:
    tenants: set[UUID] = field(default_factory=set)
    #: 平台级的改动（参数写法）：所有企业都要重新加载
    all_tenants: bool = False
    keys_changed: bool = False
    evict_digests: set[str] = field(default_factory=set)


def connect(redis: Any | None, notices: Notices | None = None) -> None:
    """进程启动时接上（管理平台、命令行）；停下来时 connect(None)。"""
    global _redis, _notices
    _redis = redis
    _notices = notices


def mark(
    session: AsyncSession,
    *,
    tenant: UUID | None = None,
    tenant_changed: bool = True,
    keys_changed: bool = False,
    evict_digests: Iterable[str] = (),
) -> None:
    """tenant 不给就是当前企业；当前不在任何企业里（平台级的改动）就是所有企业。"""
    pending = session.info.get(_KEY)
    if not isinstance(pending, _PendingChange):
        pending = _PendingChange()
        session.info[_KEY] = pending
    if tenant_changed:
        changed = tenant if tenant is not None else TenantScope.current()
        if changed is None:
            pending.all_tenants = True
        else:
            pending.tenants.add(changed)
    pending.evict_digests.update(d for d in evict_digests if d)
    if keys_changed or pending.evict_digests:
        pending.keys_changed = True


async def flush(session: AsyncSession) -> None:
    pending = session.info.pop(_KEY, None)
    if not isinstance(pending, _PendingChange) or _redis is None:
        return
    try:
        await VersionWatch.bump(
            _redis,
            tenants=pending.tenants,
            all_tenants=pending.all_tenants,
            keys=pending.keys_changed,
        )
    except Exception:
        logger.warning("配置版本号没加上，网关最晚 5 分钟后自己重新加载", exc_info=True)
    if _notices is None:
        return
    if pending.all_tenants:
        await _notices.send(CONFIG_CHANGED)
    elif pending.tenants:
        await _notices.send(CONFIG_CHANGED, *pending.tenants)
    if pending.keys_changed:
        await _notices.send(KEYS_CHANGED, *pending.evict_digests)
