"""系统参数（应用配置库 atlas_appconfig）：运营中心「系统参数」里改，每次用到时读库，
不用改代码再发版（Demo 式代码排查 2026-12-17 #10）。

    space.upload_max_mb   流程空间里上传的单个文件最大多少 MB
    settings.py 的 param 字段  用户中心、Agent 平台的地址，后台任务的间隔（LiveParams 刷新）

★ 每次新建 AppConfig（teamflow_config()）：会话工厂跟着当前的数据库引擎走。
"""

from __future__ import annotations

from atlas_appconfig import AppConfig, ConfigKey, param_keys

from .db.session import get_sessionmaker
from .settings import TFSettings

__all__ = ["CONFIG_KEYS", "MB", "UPLOAD_MAX_MB", "teamflow_config"]

MB = 1024 * 1024

UPLOAD_MAX_MB = ConfigKey(
    "space.upload_max_mb", int, default=50, description="流程空间里上传的单个文件最大多少 MB"
)

#: 本服务在应用配置库里登记的全部 key（系统参数，只有运营中心能改）
CONFIG_KEYS = [UPLOAD_MAX_MB, *param_keys(TFSettings)]


def teamflow_config() -> AppConfig:
    return AppConfig(get_sessionmaker(), CONFIG_KEYS)
