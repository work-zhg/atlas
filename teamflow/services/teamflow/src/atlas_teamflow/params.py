from __future__ import annotations

from atlas_appconfig import AppConfig, ConfigKey, param_keys

from .db.session import get_sessionmaker
from .i18n import t
from .settings import TFSettings

__all__ = ["CONFIG_KEYS", "MB", "UPLOAD_MAX_MB", "teamflow_config"]

MB = 1024 * 1024

UPLOAD_MAX_MB = ConfigKey("space.upload_max_mb", int, default=50, description=t("param.uploadMax"))

CONFIG_KEYS = [UPLOAD_MAX_MB, *param_keys(TFSettings)]


def teamflow_config() -> AppConfig:
    return AppConfig(get_sessionmaker(), CONFIG_KEYS)
