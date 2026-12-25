from __future__ import annotations

from atlas_appconfig import AppConfig, param_keys

from .db.session import get_sessionmaker
from .settings import SkillSettings

__all__ = ["CONFIG_KEYS", "skill_config"]

CONFIG_KEYS = param_keys(SkillSettings)


def skill_config() -> AppConfig:
    return AppConfig(get_sessionmaker(), CONFIG_KEYS)
