"""系统参数（应用配置库 atlas_appconfig）：运营中心「系统参数」里改，每次用到时读库，不用改环境变量
再部署（Demo 式代码排查 2026-12-17 #10）。

    refresh.interval_s              MCP 代理多久重新拉一次工具定义
    refresh.manual_min_interval_s   管理端「立即刷新」同一个服务的最小间隔
    discovery.timeout_s             发现工具（拉 tools/list、取 OpenAPI、gRPC 反射）的超时
    settings.py 的 param 字段       用户中心、KMS 的地址，对外地址，缓存时间……（LiveParams 刷新）

★ 每次新建 AppConfig（gateway_config()）：会话工厂跟着当前的数据库引擎走。
"""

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
#: 本服务在应用配置库里登记的全部 key（系统参数，只有运营中心能改）
CONFIG_KEYS = [
    REFRESH_INTERVAL_S,
    MANUAL_REFRESH_MIN_S,
    DISCOVERY_TIMEOUT_S,
    *param_keys(GatewaySettings),
]


def gateway_config() -> AppConfig:
    return AppConfig(get_sessionmaker(), CONFIG_KEYS)
