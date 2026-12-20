"""系统参数（应用配置库 atlas_appconfig）：settings.py 里 param() 声明的字段（轮换周期、审计保留期、
用户中心的地址……）。KMS 管理台「系统参数」改（api/configs.py），LiveParams 跟着刷新。

★ 每次新建 AppConfig（kms_config()）：会话工厂跟着当前的数据库引擎走。
"""

from __future__ import annotations

from atlas_appconfig import AppConfig, param_keys

from .db.session import get_sessionmaker
from .settings import KmsSettings

__all__ = ["CONFIG_KEYS", "kms_config"]

#: 本服务在应用配置库里登记的全部 key
CONFIG_KEYS = param_keys(KmsSettings)


def kms_config() -> AppConfig:
    return AppConfig(get_sessionmaker(), CONFIG_KEYS)
