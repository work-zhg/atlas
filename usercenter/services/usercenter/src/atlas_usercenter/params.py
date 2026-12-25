from __future__ import annotations

from atlas_appconfig import AppConfig, param_keys

from .db.session import get_sessionmaker
from .settings import UCSettings

__all__ = ["CONFIG_KEYS", "uc_config"]

CONFIG_KEYS = param_keys(UCSettings)


def uc_config() -> AppConfig:
    return AppConfig(get_sessionmaker(), CONFIG_KEYS)
