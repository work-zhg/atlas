"""系统参数（c4-model/report/code-ops.html 的 ReportSettings）：用 atlas_appconfig 声明成系统一档，
运营人员在运营中心改（/ops/v1/configs）。

★ 进程里留几秒（ParamSource.ttl_s），同一时刻只读一次库：取数请求已经占着一个数据库连接，
  每个请求再另开一个连接读参数，并发一高连接池就被占满、互相等（12-14 实测 22 个并发卡 30 秒）。
  改了参数几秒内生效。

★ 每个分析库可以在自己的设置里把超时、
  同时查询数设得更严（connections/model.py 的 QueryLimits.clamp），
  不能更松。
"""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass

from atlas_appconfig import AppConfig, ConfigKey, param_keys
from atlas_netguard import LOCAL_NETWORKS

from .settings import ReportSettings

__all__ = ["CONFIG_KEYS", "ParamSource", "Params"]

ROW_LIMIT = ConfigKey(
    "query.row_limit", int, default=5000, description="一张图最多取多少行（多取一行判断是否超了）"
)
DEFAULT_TIMEOUT_S = ConfigKey(
    "query.default_timeout_s",
    int,
    default=30,
    description="分析库查询超时（秒）：新分析库的默认值，也是上限",
)
DEFAULT_CONCURRENCY = ConfigKey(
    "query.default_concurrency",
    int,
    default=8,
    description="每个分析库同时查询数：新分析库的默认值，也是上限",
)
CACHE_TTL_S = ConfigKey(
    "query.cache_ttl_s", int, default=300, description="取数结果在缓存里留多久（秒）"
)
SLOT_WAIT_S = ConfigKey(
    "query.slot_wait_s",
    int,
    default=3,
    description="分析库同时查询满了时等多久（秒），还等不到就回「排队中」",
)
DENIED_NETWORKS = ConfigKey(
    "conn.denied_networks",
    list[str],
    default=list(LOCAL_NETWORKS),
    description=(
        "分析库地址还不能落在这些网段（默认是本机、链路本地）。集群 Pod / Service 网段和节点地址"
        "由部署注入、一律拒绝，不用写在这里；同一 VPC 里的其他平台主机、宿主机的网桥这类加在这里"
    ),
)
ALLOWED_NETWORKS: ConfigKey[list[str]] = ConfigKey(
    "conn.allowed_networks",
    list[str],
    default=[],
    description=(
        "例外：落在拒绝的网段里、但可以作为分析库的地址（如集群里专门放的演示库，写到 /32）"
    ),
)
SCHEMA_DUE_MINUTES = ConfigKey(
    "schema_check.due_minutes",
    int,
    default=60,
    description="每个数据集多久和分析库核对一次表结构（分钟）",
)

#: ParamSource 按请求读的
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
#: 本服务在应用配置库里登记的全部 key（系统参数，只有运营中心能改）：
#: 加上 settings.py 的 param 字段（LiveParams 刷新）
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
    """取全部系统参数。fixed 给了就不读库（测试）。

    读到的值留 ttl_s 秒；过期后第一个来的人去读，同时来的人等他的结果（一个进程同一时刻最多
    一个连接在读参数）。
    """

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
