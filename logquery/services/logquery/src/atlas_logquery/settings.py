"""日志查询的设置（环境变量前缀 ATLAS_LOGQUERY_）。

部署配置   库、运营接口的签名密钥
系统参数   日志库的地址、一次最多查多长时间、多少行。★ 不从环境变量读；部署时的初始值见
           deploy/local/params/logquery.json
"""

from __future__ import annotations

from functools import lru_cache

from atlas_appconfig import param
from atlas_servicekit import ServiceSettings
from pydantic import SecretStr
from pydantic_settings import SettingsConfigDict

__all__ = ["LogQuerySettings", "get_settings"]


class LogQuerySettings(ServiceSettings):
    config_name = "logquery"
    model_config = SettingsConfigDict(env_prefix="ATLAS_LOGQUERY_")

    http_port: int = 8160

    # ══════════════════════════════════════════ 部署配置

    #: 日志查询库：只记谁、什么时候、查了什么
    database_url: str = "postgresql+asyncpg://atlas:atlas@localhost:5433/atlas_logquery"
    #: 运营接口（/ops/v1）的签名密钥，和运营中心里登记本服务时的一致。空 = 没启用（一律 403）
    ops_api_key: SecretStr | None = None

    # ══════════════════════════════════════════ 系统参数

    logs_url: str = param(
        "http://127.0.0.1:9428",
        name="logs.base_url",
        restart=True,
        description="日志库 VictoriaLogs 的地址（只在集群内；它没有登录，只让本服务连）",
    )
    query_timeout_s: int = param(
        15, name="query.timeout_s", ge=1, le=120, description="一次查询最多跑几秒，超过就停"
    )
    query_max_hours: int = param(
        168, name="query.max_hours", ge=1, description="一次最多查多长时间（小时）"
    )
    query_max_rows: int = param(
        500, name="query.max_rows", ge=50, le=5000, description="一次最多返回多少行"
    )
    record_keep_days: int = param(
        180, name="records.keep_days", ge=30, description="查询记录（谁查了什么）留多少天"
    )


@lru_cache
def get_settings() -> LogQuerySettings:
    return LogQuerySettings()
