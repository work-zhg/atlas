from __future__ import annotations

from functools import lru_cache

from atlas_appconfig import param
from atlas_servicekit import ServiceSettings
from pydantic import Field, SecretStr
from pydantic_settings import SettingsConfigDict

from .i18n import t

__all__ = ["GatewaySettings", "get_settings"]


class GatewaySettings(ServiceSettings):
    config_name = "mcpgateway"
    model_config = SettingsConfigDict(env_prefix="ATLAS_MCPGW_", populate_by_name=True)

    http_port: int = 8070

    #: 网关库：同一 PG 实例上的独立 database
    database_url: str = "postgresql+asyncpg://atlas:atlas@localhost:5433/atlas_mcpgateway"
    #: 允许连的内部网段（CIDR）。上游地址由租户填写，默认不许指向回环、私有网段、链路本地等
    #: 内部地址（upstream/guard.py）；私有化部署里上游确实在内网的，把网段加在这里。
    #: ★ 防 SSRF 的安全边界，所以是部署配置
    upstream_allow_cidrs: list[str] = Field(default_factory=list)
    #: 运营接口（/ops/v1）的签名密钥，和运营中心里登记本服务时的一致。空 = 没启用（一律 403）
    ops_api_key: SecretStr | None = None
    #: 验 Atlas 签发的身份凭据（X-Identity-Grant）用的密钥，和 Atlas 的 MCP_IDENTITY_GRANT_SECRET
    #: 一致。空 = 不认身份凭据：带了的一律拒绝（grant_invalid），没带的照旧按 Key 的主体
    identity_grant_secret: SecretStr | None = None
    #: OTel Collector 的地址（OTLP/HTTP，如 http://host:4318）；空 = 不导出 Trace
    otel_endpoint: str | None = None

    public_url: str = param(
        "",
        name="public.url",
        description=(t("params.publicUrl")),
    )
    connect_timeout_s: float = param(
        10.0,
        name="upstream.connect_timeout_s",
        restart=True,
        gt=0,
        description=t("params.connectTimeout"),
    )
    maintainer_tick_s: float = param(
        60.0,
        name="refresh.tick_s",
        restart=True,
        ge=0,
        description=(t("params.maintainSeconds")),
    )

    uc_base_url: str = param(
        "http://127.0.0.1:8030",
        name="uc.base_url",
        restart=True,
        description=t("params.userCenterUrl"),
    )
    uc_app_code: str = param(
        "mcp-gateway",
        name="uc.app_code",
        restart=True,
        description=(t("params.appCode")),
    )
    perm_cache_ttl_s: float = param(
        30.0,
        name="uc.perm_cache_ttl_s",
        restart=True,
        ge=0,
        description=t("params.accessCache"),
    )
    authz_ttl_s: float = param(
        30.0,
        name="uc.authz_ttl_s",
        restart=True,
        ge=0,
        description=t("params.snapshotCache"),
    )

    kms_url: str = param(
        "http://127.0.0.1:8110",
        name="kms.url",
        restart=True,
        description=t("params.kmsUrl"),
    )
    kms_rewrap_interval_s: float = param(
        86_400.0,
        name="kms.rewrap_interval_s",
        restart=True,
        ge=0,
        description=t("params.rewrapSeconds"),
    )

    client_types: dict[str, str] = param(
        {"Agent": "atlas"},
        name="client_key.types",
        description=(t("params.clientTypes")),
    )
    provision_apps: list[str] = param(
        ["atlas"],
        name="provision.apps",
        description=(t("params.registerApps")),
    )

    def client_type_apps(self) -> dict[str, list[str]]:
        return {
            t: [a.strip() for a in apps.split(",") if a.strip()]
            for t, apps in self.client_types.items()
        }


@lru_cache
def get_settings() -> GatewaySettings:
    return GatewaySettings()
