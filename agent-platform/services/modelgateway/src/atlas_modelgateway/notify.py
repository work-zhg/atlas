from __future__ import annotations

import logging
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any, ClassVar
from uuid import UUID

from atlas_notices import Notices
from atlas_tenancy import TenantScope
from sqlalchemy.ext.asyncio import AsyncSession

from .shared.notices import CONFIG_CHANGED, KEYS_CHANGED
from .shared.sync import VersionWatch

__all__ = ["ConfigNotifier"]

logger = logging.getLogger(__name__)

_KEY = "config_changed"


@dataclass
class _PendingChange:
    tenants: set[UUID] = field(default_factory=set)
    all_tenants: bool = False
    keys_changed: bool = False
    evict_digests: set[str] = field(default_factory=set)


class ConfigNotifier:
    _redis: ClassVar[Any | None] = None
    _notices: ClassVar[Notices | None] = None

    @classmethod
    def connect(cls, redis: Any | None, notices: Notices | None = None) -> None:
        cls._redis = redis
        cls._notices = notices

    @classmethod
    def mark(
        cls,
        session: AsyncSession,
        *,
        tenant: UUID | None = None,
        tenant_changed: bool = True,
        keys_changed: bool = False,
        evict_digests: Iterable[str] = (),
    ) -> None:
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

    @classmethod
    async def flush(cls, session: AsyncSession) -> None:
        pending = session.info.pop(_KEY, None)
        if not isinstance(pending, _PendingChange) or cls._redis is None:
            return
        try:
            await VersionWatch.bump(
                cls._redis,
                tenants=pending.tenants,
                all_tenants=pending.all_tenants,
                keys=pending.keys_changed,
            )
        except Exception:
            logger.warning("配置版本号没加上，网关最晚 5 分钟后自己重新加载", exc_info=True)
        if cls._notices is None:
            return
        if pending.all_tenants:
            await cls._notices.send(CONFIG_CHANGED)
        elif pending.tenants:
            await cls._notices.send(CONFIG_CHANGED, *pending.tenants)
        if pending.keys_changed:
            await cls._notices.send(KEYS_CHANGED, *pending.evict_digests)
