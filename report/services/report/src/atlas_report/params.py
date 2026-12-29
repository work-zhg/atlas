from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass

from atlas_appconfig import AppConfig, ConfigKey, param_keys
from atlas_netguard import LOCAL_NETWORKS

from .i18n import t
from .settings import ReportSettings

__all__ = ["CONFIG_KEYS", "ParamSource", "Params"]

ROW_LIMIT = ConfigKey("query.row_limit", int, default=5000, description=t("param.rowLimit"))
DEFAULT_TIMEOUT_S = ConfigKey(
    "query.default_timeout_s",
    int,
    default=30,
    description=t("param.timeout"),
)
DEFAULT_CONCURRENCY = ConfigKey(
    "query.default_concurrency",
    int,
    default=8,
    description=t("param.concurrency"),
)
CACHE_TTL_S = ConfigKey("query.cache_ttl_s", int, default=300, description=t("param.cacheTtl"))
SLOT_WAIT_S = ConfigKey(
    "query.slot_wait_s",
    int,
    default=3,
    description=t("param.queueWait"),
)
DENIED_NETWORKS = ConfigKey(
    "conn.denied_networks",
    list[str],
    default=list(LOCAL_NETWORKS),
    description=(t("param.denyNets")),
)
ALLOWED_NETWORKS: ConfigKey[list[str]] = ConfigKey(
    "conn.allowed_networks",
    list[str],
    default=[],
    description=(t("param.allowNets")),
)
SCHEMA_DUE_MINUTES = ConfigKey(
    "schema_check.due_minutes",
    int,
    default=60,
    description=t("param.schemaCheck"),
)

_SOURCE_KEYS = [
    ROW_LIMIT,
    DEFAULT_TIMEOUT_S,
    DEFAULT_CONCURRENCY,
    CACHE_TTL_S,
    SLOT_WAIT_S,
    DENIED_NETWORKS,
    ALLOWED_NETWORKS,
    SCHEMA_DUE_MINUTES,
]
CONFIG_KEYS = [*_SOURCE_KEYS, *param_keys(ReportSettings)]


@dataclass(frozen=True)
class Params:
    row_limit: int = 5000
    default_timeout_s: int = 30
    default_concurrency: int = 8
    cache_ttl_s: int = 300
    slot_wait_s: int = 3
    denied_networks: tuple[str, ...] = tuple(DENIED_NETWORKS.default)
    allowed_networks: tuple[str, ...] = ()
    schema_due_minutes: int = 60


class ParamSource:
    def __init__(
        self, config: AppConfig | None, *, fixed: Params | None = None, ttl_s: float = 5.0
    ) -> None:
        self.config = config
        self.fixed = fixed
        self.ttl_s = ttl_s
        self._value: Params | None = None
        self._expires = 0.0
        self._lock = asyncio.Lock()

    async def load(self) -> Params:
        if self.fixed is not None or self.config is None:
            return self.fixed or Params()
        if self._value is not None and time.monotonic() < self._expires:
            return self._value
        async with self._lock:
            if self._value is None or time.monotonic() >= self._expires:
                self._value = await self._read(self.config)
                self._expires = time.monotonic() + self.ttl_s
            return self._value

    @staticmethod
    async def _read(config: AppConfig) -> Params:
        values = await config.get_many(*_SOURCE_KEYS)
        row, timeout, conc, ttl, wait, denied, allowed, due = values
        return Params(
            row_limit=max(1, int(row)),
            default_timeout_s=max(1, int(timeout)),
            default_concurrency=max(1, int(conc)),
            cache_ttl_s=max(0, int(ttl)),
            slot_wait_s=max(0, int(wait)),
            denied_networks=tuple(str(n) for n in denied),
            allowed_networks=tuple(str(n) for n in allowed),
            schema_due_minutes=max(1, int(due)),
        )
