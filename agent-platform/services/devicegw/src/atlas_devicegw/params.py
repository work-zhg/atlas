from __future__ import annotations

from atlas_appconfig import AppConfig, param_keys
from atlas_servicekit import make_engine, make_sessions
from sqlalchemy.ext.asyncio import AsyncEngine

from .settings import GatewaySettings

__all__ = ["CONFIG_KEYS", "gateway_config", "params_engine"]

CONFIG_KEYS = param_keys(GatewaySettings)


def params_engine(settings: GatewaySettings) -> AsyncEngine:
    return make_engine(settings, settings.database_url, pool_size=2, max_overflow=2)


def gateway_config(engine: AsyncEngine) -> AppConfig:
    return AppConfig(make_sessions(engine), CONFIG_KEYS)
