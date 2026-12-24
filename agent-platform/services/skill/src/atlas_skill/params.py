"""系统参数（应用配置库 atlas_appconfig）：settings.py 里 param() 声明的字段（用户中心的地址、
审查规则、技能包上限……）。运营应用「系统参数」改（运营接口 /ops/v1/configs），LiveParams 跟着刷新。

★ 每次新建 AppConfig（skill_config()）：会话工厂跟着当前的数据库引擎走。
"""

from __future__ import annotations

from atlas_appconfig import AppConfig, param_keys

from .db.session import get_sessionmaker
from .settings import SkillSettings

__all__ = ["CONFIG_KEYS", "skill_config"]

#: 本服务在应用配置库里登记的全部 key（系统参数，只有运营中心能改）
CONFIG_KEYS = param_keys(SkillSettings)


def skill_config() -> AppConfig:
    return AppConfig(get_sessionmaker(), CONFIG_KEYS)
