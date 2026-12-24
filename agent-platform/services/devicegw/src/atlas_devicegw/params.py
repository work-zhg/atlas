"""系统参数（应用配置库 atlas_appconfig）：settings.py 里 param() 声明的字段。运营应用「系统参数」改
（运营接口 /ops/v1/configs），ServiceParams 跟着刷新。

★ 本服务的库里只有应用配置的表：在线表、会话登记仍在 Redis（多个实例共享、带过期）。
"""

from __future__ import annotations

from atlas_appconfig import AppConfig, param_keys
from atlas_servicekit import make_engine, make_sessions
from sqlalchemy.ext.asyncio import AsyncEngine

from .settings import GatewaySettings

__all__ = ["CONFIG_KEYS", "gateway_config", "params_engine"]

#: 本服务在应用配置库里登记的全部 key（系统参数，只有运营中心能改）
CONFIG_KEYS = param_keys(GatewaySettings)


def params_engine(settings: GatewaySettings) -> AsyncEngine:
    """连自己的库。

    ★ 只有系统参数用它（每个实例几秒看一眼有没有改过、运营中心偶尔来改），池给小一点。
    """
    return make_engine(settings, settings.database_url, pool_size=2, max_overflow=2)


def gateway_config(engine: AsyncEngine) -> AppConfig:
    return AppConfig(make_sessions(engine), CONFIG_KEYS)
