from __future__ import annotations

from atlas_appconfig import AppConfig, param_keys

from .db.session import get_sessionmaker
from .settings import KmsSettings

__all__ = ["CONFIG_KEYS", "kms_config"]

CONFIG_KEYS = param_keys(KmsSettings)


def kms_config() -> AppConfig:
    return AppConfig(get_sessionmaker(), CONFIG_KEYS)
