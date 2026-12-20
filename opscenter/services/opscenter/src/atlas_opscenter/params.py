"""系统参数（应用配置库 atlas_appconfig）：settings.py 里 param() 声明的字段。运营中心「系统参数 ›
运营中心」改（经自己的运营接口 /ops/v1/configs），LiveParams 跟着刷新。

★ 应用配置的表和运营库在同一个库里（库自带迁移，版本表单独一张）。
"""

from __future__ import annotations

from atlas_appconfig import AppConfig, param_keys
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker, create_async_engine

from .settings import OpsSettings

__all__ = ["CONFIG_KEYS", "ops_config", "params_engine"]

#: 本服务在应用配置库里登记的全部 key（系统参数，只有运营中心能改）
CONFIG_KEYS = param_keys(OpsSettings)


def params_engine(settings: OpsSettings) -> AsyncEngine:
    """系统参数用的连接：每个实例几秒看一眼有没有改过、运营人员偶尔来改，池给小一点。"""
    return create_async_engine(
        settings.database_url, pool_pre_ping=True, pool_size=2, max_overflow=2
    )


def ops_config(engine: AsyncEngine) -> AppConfig:
    return AppConfig(async_sessionmaker(engine, expire_on_commit=False), CONFIG_KEYS)
