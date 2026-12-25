from __future__ import annotations

from atlas_appconfig import AppConfig, param_keys

from .db.session import get_sessionmaker
from .settings import CodeRepoSettings

__all__ = ["CONFIG_KEYS", "coderepo_config"]

CONFIG_KEYS = param_keys(CodeRepoSettings)


def coderepo_config() -> AppConfig:
    return AppConfig(get_sessionmaker(), CONFIG_KEYS)
