from __future__ import annotations

from functools import lru_cache

from atlas_appconfig import param
from atlas_servicekit import ServiceSettings
from pydantic import SecretStr
from pydantic_settings import SettingsConfigDict

from .i18n import t

__all__ = ["LogQuerySettings", "get_settings"]


class LogQuerySettings(ServiceSettings):
    config_name = "logquery"
    model_config = SettingsConfigDict(env_prefix="ATLAS_LOGQUERY_")

    http_port: int = 8160

    #: 日志查询库：只记谁、什么时候、查了什么
    database_url: str = "postgresql+asyncpg://atlas:atlas@localhost:5433/atlas_logquery"
    #: 运营接口（/ops/v1）的签名密钥，和运营中心里登记本服务时的一致。空 = 没启用（一律 403）
    ops_api_key: SecretStr | None = None

    logs_url: str = param(
        "http://127.0.0.1:9428",
        name="logs.base_url",
        restart=True,
        description=t("param.storeUrl"),
    )
    query_timeout_s: int = param(
        15, name="query.timeout_s", ge=1, le=120, description=t("param.queryTimeout")
    )
    query_max_hours: int = param(168, name="query.max_hours", ge=1, description=t("param.maxHours"))
    query_max_rows: int = param(
        500, name="query.max_rows", ge=50, le=5000, description=t("param.maxRows")
    )
    record_keep_days: int = param(
        180, name="records.keep_days", ge=30, description=t("param.recordDays")
    )


@lru_cache
def get_settings() -> LogQuerySettings:
    return LogQuerySettings()
