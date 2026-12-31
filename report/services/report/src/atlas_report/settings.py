from __future__ import annotations

from functools import lru_cache
from typing import Annotated
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from atlas_appconfig import code_default, param
from atlas_servicekit import ServiceSettings
from pydantic import AfterValidator, Field, SecretStr
from pydantic_settings import SettingsConfigDict

from .access.catalog import ReportCatalog
from .i18n import t

__all__ = ["ReportSettings", "get_settings"]


def _known_timezone(value: str) -> str:
    try:
        ZoneInfo(value)
    except ZoneInfoNotFoundError as exc:
        raise ValueError(t("param.unknownZone", value=value)) from exc
    return value


class ReportSettings(ServiceSettings):
    config_name = "report"
    model_config = SettingsConfigDict(env_prefix="ATLAS_REPORT_")

    http_port: int = 8130
    #: 元数据库：数据源连接、数据集、看板。数据源里的业务数据不复制进来
    database_url: str = "postgresql+asyncpg://atlas:atlas@localhost:5433/atlas_report"
    #: 取数结果缓存、查询合并、同时查询槽位、表结构缓存
    redis_url: str = "redis://localhost:6380/0"
    #: Redis 键的服务段：atlas:{redis_service}:t:{企业}:…（测试用别的值，不碰开发数据）
    redis_service: str = "report"
    cors_origins: list[str] = Field(default_factory=list)
    #: 平台自己的网段（集群 Pod / Service 网段、节点地址）：数据源地址落在里面一律拒绝。
    #: 部署时注入（deploy/local/apply.sh 从集群探测），不在代码里猜常见网段；
    #: 系统参数 conn.allowed_networks 可开例外。★ 防 SSRF 的安全边界，所以是部署配置
    platform_networks: list[str] = Field(default_factory=list)
    #: 运营接口（/ops/v1）的签名密钥，和运营中心里登记本服务时的一致。空 = 没启用（一律 403）
    ops_api_key: SecretStr | None = None

    #: 数据视图的只读账号（报表用的那一个）的口令。空 = 没有分析库，只能用自有数据源
    view_password: SecretStr | None = None

    #: 「报表数据集」数据编码：只有私有数据集登记成它的数据对象
    uc_data_code: str = code_default(ReportCatalog.DATA_TYPE)
    #: KMS 里的密钥编码（调用方 report：加密、解密、换新；deploy/local/kms-keys.json 建）
    kms_key: str = code_default("report.connection-password")

    uc_base_url: str = param(
        "http://127.0.0.1:8030",
        name="uc.base_url",
        restart=True,
        description=t("param.ucUrl"),
    )
    uc_app_code: str = param(
        "report",
        name="uc.app_code",
        restart=True,
        description=t("param.appCode"),
    )
    authz_ttl_s: float = param(
        30.0,
        name="uc.authz_ttl_s",
        restart=True,
        ge=0,
        description=t("param.accessTtl"),
    )
    uc_timeout_s: float = param(
        10.0, name="uc.timeout_s", restart=True, gt=0, description=t("param.ucTimeout")
    )

    kms_url: str = param(
        "http://127.0.0.1:8110",
        name="kms.url",
        restart=True,
        description=t("param.kmsUrl"),
    )

    timezone: Annotated[str, AfterValidator(_known_timezone)] = param(
        "Asia/Shanghai",
        name="dashboard.timezone",
        description=t("param.timezone"),
    )
    web_base_url: str = param("", name="web.base_url", description=t("param.webUrl"))
    views_host: str = param("", name="views.host", description=t("param.viewsHost"))
    views_port: int = param(
        9030, name="views.port", ge=1, le=65535, description=t("param.viewsPort")
    )
    views_account: str = param(
        "view_report", name="views.account", description=t("param.viewsAccount")
    )
    prometheus_url: str = param(
        "", name="prometheus.base_url", restart=True, description=t("param.prometheusUrl")
    )


@lru_cache
def get_settings() -> ReportSettings:
    return ReportSettings()
