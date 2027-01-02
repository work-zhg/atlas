from __future__ import annotations

from functools import lru_cache

from atlas_appconfig import param
from atlas_servicekit import ServiceSettings
from pydantic import Field, SecretStr
from pydantic_settings import SettingsConfigDict

from .i18n import t

__all__ = ["GatewaySettings", "get_settings"]


class GatewaySettings(ServiceSettings):
    config_name = "modelgateway"
    model_config = SettingsConfigDict(env_prefix="ATLAS_MODELGW_", populate_by_name=True)

    http_port: int = 8090
    #: 模型网关进程（gateway 命令）的端口；管理平台用 http_port
    gateway_port: int = 8091

    #: 平台库：同一 PG 实例上的独立 database
    database_url: str = "postgresql+asyncpg://atlas:atlas@localhost:5433/atlas_modelgateway"
    #: 几个网关实例共用的状态（线路冷却、账号异常、计数、花费、配置版本号）。空 = 只记在进程里
    redis_url: str | None = None
    #: 旧的本地信封加密主密钥（逗号分隔）。改交 KMS 以后只用来读旧列（迁移期间、kms-migrate），
    #: 下个版本删旧列时一起去掉
    secret_keys: SecretStr | None = None
    #: 海外供应商的出网代理（账号的出网方式选「经出网代理」时用）
    egress_proxy: str | None = None
    #: 允许的内网网段：上游确实在内网时（自部署 vLLM）加进来；默认内网地址一律不连。
    #: ★ 防 SSRF 的安全边界，所以是部署配置
    upstream_allow_cidrs: list[str] = Field(default_factory=list)
    #: 运营接口的签名密钥（运营中心给）。空 = 运营接口一律 403
    ops_api_key: SecretStr | None = None

    gateway_public_url: str = param(
        "",
        name="gateway.public_url",
        description=(t("config.publicUrl")),
    )

    uc_base_url: str = param(
        "http://127.0.0.1:8030",
        name="uc.base_url",
        restart=True,
        description=t("config.ucUrl"),
    )
    uc_app_code: str = param(
        "model-gateway",
        name="uc.app_code",
        restart=True,
        description=(t("config.ucApp")),
    )
    perm_cache_ttl_s: float = param(
        30.0,
        name="uc.perm_cache_ttl_s",
        restart=True,
        ge=0,
        description=t("config.grantCache"),
    )
    perm_stale_max_s: float = param(
        3600.0,
        name="uc.perm_stale_max_s",
        restart=True,
        ge=0,
        description=t("config.grantStale"),
    )
    authz_ttl_s: float = param(
        30.0,
        name="uc.authz_ttl_s",
        ge=0,
        description=t("config.authzCache"),
    )

    kms_url: str = param(
        "http://127.0.0.1:8110",
        name="kms.url",
        restart=True,
        description=t("config.kmsUrl"),
    )
    kms_gateway_caller: str = param(
        "llm",
        name="kms.gateway_caller",
        restart=True,
        description=(t("config.kmsCaller")),
    )
    kms_rewrap_interval_s: float = param(
        86_400.0,
        name="kms.rewrap_interval_s",
        restart=True,
        ge=0,
        description=t("config.rewrapEvery"),
    )

    client_types: dict[str, str] = param(
        {"Agent": "atlas", "Service": "atlas,skill"},
        name="client_key.types",
        description=(t("config.clientTypes")),
    )
    client_key_default_public: list[str] = param(
        ["Agent", "Service"],
        name="client_key.default_public",
        description=(t("config.publicByDefault")),
    )

    first_content_timeout_s: float = param(
        600.0,
        name="call.first_content_timeout_s",
        gt=0,
        description=t("config.firstContent"),
    )
    total_first_content_timeout_s: float = param(
        0.0,
        name="call.total_first_content_timeout_s",
        ge=0,
        description=(t("config.totalFirstContent")),
    )
    idle_timeout_s: float = param(
        300.0,
        name="call.idle_timeout_s",
        gt=0,
        description=t("config.idle"),
    )
    keepalive_interval_s: float = param(
        15.0,
        name="call.keepalive_interval_s",
        gt=0,
        description=t("config.keepalive"),
    )
    max_attempts: int = param(4, name="call.max_attempts", ge=1, description=t("config.attempts"))
    drain_timeout_s: int = param(
        120,
        name="gateway.drain_timeout_s",
        restart=True,
        ge=0,
        description=(t("config.drain")),
    )
    config_check_interval_s: float = param(
        1.0,
        name="gateway.config_check_interval_s",
        restart=True,
        gt=0,
        description=t("config.versionCheck"),
    )
    config_fallback_reload_s: float = param(
        30.0,
        name="gateway.config_fallback_reload_s",
        restart=True,
        gt=0,
        description=t("config.fallbackReload"),
    )
    key_negative_ttl_s: float = param(
        10.0,
        name="gateway.key_negative_ttl_s",
        restart=True,
        ge=0,
        description=t("config.unknownKey"),
    )
    record_flush_interval_s: float = param(
        1.0,
        name="record.flush_interval_s",
        restart=True,
        gt=0,
        description=t("config.flushEvery"),
    )
    record_batch: int = param(
        200, name="record.batch", restart=True, ge=1, description=t("config.batch")
    )
    record_queue_max: int = param(
        20_000,
        name="record.queue_max",
        restart=True,
        ge=1,
        description=t("config.queueMax"),
    )

    account_check_interval_s: float = param(
        300.0,
        name="jobs.account_check_interval_s",
        restart=True,
        ge=0,
        description=t("config.accountCheck"),
    )
    key_refresh_interval_s: float = param(
        300.0,
        name="jobs.key_refresh_interval_s",
        restart=True,
        ge=0,
        description=(t("config.keyRefresh")),
    )
    call_retention_months: int = param(
        6,
        name="record.retention_months",
        restart=True,
        ge=1,
        description=t("config.retention"),
    )

    def client_type_apps(self) -> dict[str, list[str]]:
        return {
            t: [a.strip() for a in apps.split(",") if a.strip()]
            for t, apps in self.client_types.items()
        }

    def master_keys(self) -> list[str]:
        raw = self.secret_keys.get_secret_value() if self.secret_keys else ""
        return [k for k in raw.split(",") if k.strip()]


@lru_cache
def get_settings() -> GatewaySettings:
    return GatewaySettings()
