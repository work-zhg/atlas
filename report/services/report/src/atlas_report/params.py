"""系统参数（c4-model/report/code-ops.html 的 ReportSettings）：用 atlas_appconfig 声明成系统一档，
运营人员在运营中心改（/ops/v1/configs），每次用时读库、不缓存。

★ 每个分析库可以在自己的设置里把超时、
  同时查询数设得更严（connections/model.py 的 QueryLimits.clamp），
  不能更松。
"""

from __future__ import annotations

from dataclasses import dataclass

from atlas_appconfig import AppConfig, ConfigKey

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
    default=[
        "127.0.0.0/8",
        "::1/128",
        "0.0.0.0/8",
        "169.254.0.0/16",
        "fe80::/10",
        "10.42.0.0/16",
        "10.43.0.0/16",
        "10.96.0.0/12",
        "10.244.0.0/16",
    ],
    description=(
        "分析库地址不能落在这些网段"
        "（平台自己的网络：集群 Pod / Service、节点、本机、云平台内部地址）"
    ),
)
SCHEMA_DUE_MINUTES = ConfigKey(
    "schema_check.due_minutes",
    int,
    default=60,
    description="每个数据集多久和分析库核对一次表结构（分钟）",
)

#: 本服务在应用配置库里登记的全部 key（系统参数，只有运营中心能改）
CONFIG_KEYS = [
    ROW_LIMIT,
    DEFAULT_TIMEOUT_S,
    DEFAULT_CONCURRENCY,
    CACHE_TTL_S,
    SLOT_WAIT_S,
    DENIED_NETWORKS,
    SCHEMA_DUE_MINUTES,
]


@dataclass(frozen=True)
class Params:
    row_limit: int = 5000
    default_timeout_s: int = 30
    default_concurrency: int = 8
    cache_ttl_s: int = 300
    slot_wait_s: int = 3
    denied_networks: tuple[str, ...] = tuple(DENIED_NETWORKS.default)
    schema_due_minutes: int = 60


class ParamSource:
    """取一次全部系统参数。fixed 给了就不读库（测试）。"""

    def __init__(self, config: AppConfig | None, *, fixed: Params | None = None) -> None:
        self.config = config
        self.fixed = fixed

    async def load(self) -> Params:
        if self.fixed is not None or self.config is None:
            return self.fixed or Params()
        values = await self.config.get_many(*CONFIG_KEYS)
        row, timeout, conc, ttl, wait, denied, due = values
        return Params(
            row_limit=max(1, int(row)),
            default_timeout_s=max(1, int(timeout)),
            default_concurrency=max(1, int(conc)),
            cache_ttl_s=max(0, int(ttl)),
            slot_wait_s=max(0, int(wait)),
            denied_networks=tuple(str(n) for n in denied),
            schema_due_minutes=max(1, int(due)),
        )
