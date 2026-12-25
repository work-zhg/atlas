from __future__ import annotations

from functools import lru_cache

from atlas_appconfig import param
from atlas_servicekit import ServiceSettings
from pydantic import Field, SecretStr
from pydantic_settings import SettingsConfigDict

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
        description=(
            "外部客户端（Claude Code、Cursor）连网关的地址，服务地址 = 它 + /mcp/{服务名}；"
            "只用来在管理端显示配置示例。空 = 还没对集群外开放"
        ),
    )
    connect_timeout_s: float = param(
        10.0,
        name="upstream.connect_timeout_s",
        restart=True,
        gt=0,
        description="调上游时建连接的超时（秒）。不设读超时：工具调用可能要很久",
    )
    maintainer_tick_s: float = param(
        60.0,
        name="refresh.tick_s",
        restart=True,
        ge=0,
        description=(
            "维护任务多久（秒）检查一次哪些服务的工具定义该重拉了（重拉间隔是"
            " refresh.interval_s）。0 = 不跑"
        ),
    )

    uc_base_url: str = param(
        "http://127.0.0.1:8030",
        name="uc.base_url",
        restart=True,
        description="用户中心的地址（授权快照、Key 被授的数据权限）",
    )
    uc_app_code: str = param(
        "mcp-gateway",
        name="uc.app_code",
        restart=True,
        description=(
            "本服务在用户中心的应用编码：内网调开放接口时写进 X-Caller-App，数据编码挂在它名下；"
            "也是调 KMS 的调用方"
        ),
    )
    perm_cache_ttl_s: float = param(
        30.0,
        name="uc.perm_cache_ttl_s",
        restart=True,
        ge=0,
        description="「Key 被授了什么」缓存多久（秒）：收回授权最多滞后这么久",
    )
    authz_ttl_s: float = param(
        30.0,
        name="uc.authz_ttl_s",
        restart=True,
        ge=0,
        description="管理接口的授权快照（操作码）缓存多久（秒）",
    )

    kms_url: str = param(
        "http://127.0.0.1:8110",
        name="kms.url",
        restart=True,
        description="KMS 的地址（只在集群内）",
    )
    kms_rewrap_interval_s: float = param(
        86_400.0,
        name="kms.rewrap_interval_s",
        restart=True,
        ge=0,
        description="多久把旧版本加密的 KMS 密文换新一次（秒，KMS 每年轮换）。0 = 不跑",
    )

    client_types: dict[str, str] = param(
        {"Agent": "atlas"},
        name="client_key.types",
        description=(
            "客户端类型 → 能创建、获取、删除这一类型 Key 的应用（用户中心应用编码，即"
            " X-Caller-App，几个用逗号隔开）。管理员在页面上可以给已登记的类型补申请"
        ),
    )
    provision_apps: list[str] = param(
        ["atlas"],
        name="provision.apps",
        description=(
            "能经内部接口替租户登记服务的应用（X-Caller-App）：Atlas 开通新租户时按它的配置登记"
        ),
    )

    def client_type_apps(self) -> dict[str, list[str]]:
        return {
            t: [a.strip() for a in apps.split(",") if a.strip()]
            for t, apps in self.client_types.items()
        }


@lru_cache
def get_settings() -> GatewaySettings:
    return GatewaySettings()
