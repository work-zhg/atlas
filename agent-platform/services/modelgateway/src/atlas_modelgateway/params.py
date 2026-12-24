"""系统参数（应用配置库 atlas_appconfig）：settings.py 里 param() 声明的字段。

运营应用「系统参数」改（管理平台的运营接口 /ops/v1/configs），管理平台和模型网关两个进程各自用
LiveParams 跟着刷新，几秒内生效；标了「重启生效」的要等重启。库是平台库（模型网关只读）。

★ 每次新建 AppConfig（platform_config()）：会话工厂跟着当前的数据库引擎走。
"""

from __future__ import annotations

from atlas_appconfig import AppConfig, param_keys

from .db.session import get_sessionmaker
from .settings import GatewaySettings

__all__ = ["CONFIG_KEYS", "platform_config"]

#: 本服务在应用配置库里登记的全部 key（系统参数，只有运营中心能改）
CONFIG_KEYS = param_keys(GatewaySettings)


def platform_config() -> AppConfig:
    return AppConfig(get_sessionmaker(), CONFIG_KEYS)
