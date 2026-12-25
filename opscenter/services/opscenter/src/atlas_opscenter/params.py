from __future__ import annotations

from atlas_appconfig import AppConfig, param_keys
from atlas_servicekit import make_engine, make_sessions
from sqlalchemy.ext.asyncio import AsyncEngine

from .settings import OpsSettings

__all__ = ["CONFIG_KEYS", "ops_config", "params_engine"]

CONFIG_KEYS = param_keys(OpsSettings)


def params_engine(settings: OpsSettings) -> AsyncEngine:
    return make_engine(settings, settings.database_url, pool_size=2, max_overflow=2)


def ops_config(engine: AsyncEngine) -> AppConfig:
    return AppConfig(make_sessions(engine), CONFIG_KEYS)
