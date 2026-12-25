from __future__ import annotations

from atlas_appconfig import AppConfig, param_keys

from .db.session import get_sessionmaker
from .settings import GatewaySettings

__all__ = ["CONFIG_KEYS", "platform_config"]

CONFIG_KEYS = param_keys(GatewaySettings)


def platform_config() -> AppConfig:
    return AppConfig(get_sessionmaker(), CONFIG_KEYS)
