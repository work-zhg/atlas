from __future__ import annotations

from atlas_appconfig import AppConfig, ConfigKey, param_keys

from .db.session import get_sessionmaker
from .i18n import t
from .settings import GatewaySettings

__all__ = [
    "CONFIG_KEYS",
    "DISCOVERY_TIMEOUT_S",
    "MANUAL_REFRESH_MIN_S",
    "REFRESH_INTERVAL_S",
    "gateway_config",
]

REFRESH_INTERVAL_S = ConfigKey(
    "refresh.interval_s", int, default=600, description=t("params.refreshInterval")
)
MANUAL_REFRESH_MIN_S = ConfigKey(
    "refresh.manual_min_interval_s",
    int,
    default=10,
    description=t("params.refreshMinimum"),
)
DISCOVERY_TIMEOUT_S = ConfigKey(
    "discovery.timeout_s",
    int,
    default=15,
    description=t("params.discoverTimeout"),
)
CONFIG_KEYS = [
    REFRESH_INTERVAL_S,
    MANUAL_REFRESH_MIN_S,
    DISCOVERY_TIMEOUT_S,
    *param_keys(GatewaySettings),
]


def gateway_config() -> AppConfig:
    return AppConfig(get_sessionmaker(), CONFIG_KEYS)
