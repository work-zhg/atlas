from __future__ import annotations

from atlas_appconfig import AppConfig, ConfigKey, param_keys

from .db.session import get_sessionmaker
from .settings import GatewaySettings

__all__ = [
    "CONFIG_KEYS",
    "DISCOVERY_TIMEOUT_S",
    "MANUAL_REFRESH_MIN_S",
    "REFRESH_INTERVAL_S",
    "gateway_config",
]

REFRESH_INTERVAL_S = ConfigKey(
    "refresh.interval_s", int, default=600, description="MCP 代理多久重新拉一次工具定义（秒）"
)
MANUAL_REFRESH_MIN_S = ConfigKey(
    "refresh.manual_min_interval_s",
    int,
    default=10,
    description="管理端「立即刷新」同一个服务的最小间隔（秒）",
)
DISCOVERY_TIMEOUT_S = ConfigKey(
    "discovery.timeout_s",
    int,
    default=15,
    description="发现工具（拉 tools/list、取 OpenAPI、gRPC 反射）的超时（秒）",
)
CONFIG_KEYS = [
    REFRESH_INTERVAL_S,
    MANUAL_REFRESH_MIN_S,
    DISCOVERY_TIMEOUT_S,
    *param_keys(GatewaySettings),
]


def gateway_config() -> AppConfig:
    return AppConfig(get_sessionmaker(), CONFIG_KEYS)
