"""系统参数（应用配置库 atlas_appconfig）：settings.py 里 param() 声明的字段。运营中心「系统参数」改
（运营接口 /ops/v1/configs），LiveParams 跟着刷新。

★ 每次新建 AppConfig（coderepo_config()）：会话工厂跟着当前的数据库引擎走。
"""

from __future__ import annotations

from atlas_appconfig import AppConfig, param_keys

from .db.session import get_sessionmaker
from .settings import CodeRepoSettings

__all__ = ["CONFIG_KEYS", "coderepo_config"]

#: 本服务在应用配置库里登记的全部 key（系统参数，只有运营中心能改）
CONFIG_KEYS = param_keys(CodeRepoSettings)


def coderepo_config() -> AppConfig:
    return AppConfig(get_sessionmaker(), CONFIG_KEYS)
