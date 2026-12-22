"""配置版本号（c4-model/modelgateway/code-gateway-config.html）。

★ 按租户隔离版本号，彻底消除「单租户改配置触发全集群所有租户重加载与重解密」的广播风暴：
    modelgw:config:version          全局兜底版本（无租户调用 bump 时递增，兼容旧调用）
    modelgw:config:keys             Key 纪元版本（改 Key / 授权时递增）
    modelgw:config:tenant:<uuid>    单租户配置版本（改账号 / 模型 / 线路时只递增本租户）
★ 版本号只是兜底，马上生效靠跨副本通知（shared/notices.py）：先加版本号、再发通知，网关收到后去看
  版本号，一定看得到新的。
"""

from __future__ import annotations

import logging
import time
from collections.abc import Iterable, Sequence
from typing import Any
from uuid import UUID

__all__ = [
    "KEY_VERSION_KEY",
    "TENANT_VERSION_PREFIX",
    "VERSION_KEY",
    "VersionWatch",
]

logger = logging.getLogger(__name__)

VERSION_KEY = "modelgw:config:version"
KEY_VERSION_KEY = "modelgw:config:keys"
TENANT_VERSION_PREFIX = "modelgw:config:tenant:"


def _decode(raw: Any) -> str:
    if raw is None:
        return "0"
    return raw.decode() if isinstance(raw, bytes) else str(raw)


class VersionWatch:
    """配置版本号观察器：一次 mget 同时读取全局版本、Key 版本和本实例已缓存租户的独立版本。

    网关状态不可用时退回按时间：每 fallback_s 秒「变一次」，也就是定期重新加载。
    """

    def __init__(
        self, redis: Any | None, *, check_s: float = 1.0, fallback_s: float = 30.0
    ) -> None:
        self._redis = redis
        self._check_s = check_s
        self._fallback_s = fallback_s
        self._global = "0"
        self._keys_ver = "0"
        self._tenant_vers: dict[UUID, str] = {}
        self._checked = 0.0

    def invalidate_poll(self) -> None:
        """收到通知后让下一次读取立刻看最新版本号，不等 check_s。"""
        self._checked = 0.0

    async def _refresh(self, tenants: Sequence[UUID] = ()) -> None:
        now = time.monotonic()
        need_new_tenant = any(t not in self._tenant_vers for t in tenants)
        if not need_new_tenant and now - self._checked < self._check_s:
            return
        self._checked = now
        if self._redis is None:
            tick = f"t{int(time.time() // self._fallback_s)}"
            self._global = tick
            self._keys_ver = tick
            for t in tenants:
                self._tenant_vers[t] = tick
            return
        try:
            names = [
                VERSION_KEY,
                KEY_VERSION_KEY,
                *(f"{TENANT_VERSION_PREFIX}{t}" for t in tenants),
            ]
            vals = await self._redis.mget(names)
            self._global = _decode(vals[0])
            self._keys_ver = _decode(vals[1])
            for t, raw in zip(tenants, vals[2:], strict=True):
                self._tenant_vers[t] = _decode(raw)
        except Exception:
            logger.warning("读不到配置版本号，按时间重新加载", exc_info=True)
            tick = f"t{int(time.time() // self._fallback_s)}"
            self._global = tick
            self._keys_ver = tick
            for t in tenants:
                self._tenant_vers[t] = tick

    async def current(self) -> str:
        """全局 + Key 复合版本号（供 Key 认证与兼容调用）。"""
        await self._refresh()
        return f"{self._global}:{self._keys_ver}"

    async def key_version(self, known_tenants: Sequence[UUID] = ()) -> str:
        await self._refresh(known_tenants)
        return f"{self._global}:{self._keys_ver}"

    async def tenant_version(self, tenant_uuid: UUID, known_tenants: Sequence[UUID] = ()) -> str:
        targets = list(dict.fromkeys([*known_tenants, tenant_uuid]))
        await self._refresh(targets)
        return f"{self._global}:{self._tenant_vers.get(tenant_uuid, '0')}"

    @staticmethod
    async def bump(
        redis: Any | None,
        *,
        tenants: Iterable[UUID] = (),
        all_tenants: bool = False,
        keys: bool = False,
    ) -> None:
        """改完配置加版本号，一次发完：给了哪几个企业就加哪几个的，别的企业不重新加载。"""
        names = [f"{TENANT_VERSION_PREFIX}{t}" for t in dict.fromkeys(tenants)]
        if all_tenants:
            names.append(VERSION_KEY)
        if keys:
            names.append(KEY_VERSION_KEY)
        if redis is None or not names:
            return
        async with redis.pipeline(transaction=False) as pipe:
            for name in names:
                pipe.incr(name)
            await pipe.execute()
