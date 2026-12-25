from __future__ import annotations

from atlas_appconfig import AppConfig, param_keys

from .db.session import get_sessionmaker
from .settings import MemorySettings

__all__ = ["CONFIG_KEYS", "memory_config"]

CONFIG_KEYS = param_keys(MemorySettings)


def memory_config() -> AppConfig:
    return AppConfig(get_sessionmaker(), CONFIG_KEYS)
