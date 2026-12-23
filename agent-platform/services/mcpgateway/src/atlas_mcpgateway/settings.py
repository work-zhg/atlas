"""MCP 网关的设置（环境变量前缀 ATLAS_MCPGW_），分两类（atlas_appconfig/live.py）：

    部署配置   运维管的、和安全有关的：连自己的库、运营接口和身份凭据的密钥、允许连的内网网段
               （防 SSRF）。来自配置文件 / K8s Secret
    系统参数   其余全部（param 字段，和 params.py 里的 key 一起）：用户中心、KMS 的地址，缓存时间，
               客户端类型……值在应用配置里，运营中心「系统参数」改，几秒内生效（标了「重启生效」的
               要等重启）。★ 不从环境变量读；部署时的初始值见 deploy/local/params/mcpgateway.json

★ 上游的凭据不在这里：是服务上的密钥，在管理端登记、交 KMS 加密存。
★ Trace 发到 otel_endpoint；没配时仍认 OpenTelemetry 的标准环境变量（invocation/trace.py）。
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from atlas_appconfig import AppSettings, param
from pydantic import Field, SecretStr
from pydantic_settings import SettingsConfigDict

__all__ = ["GatewaySettings", "get_settings"]


def _repo_root() -> Path:
    """仓库根：往上第一个有 uv.lock 的目录。装进镜像后找不到，退回 parents[3]。"""
    here = Path(__file__).resolve()
    return next((p for p in here.parents if (p / "uv.lock").is_file()), here.parents[3])


_REPO_ENV = _repo_root() / ".env"


class GatewaySettings(AppSettings):
    config_name = "mcpgateway"
    model_config = SettingsConfigDict(
        env_prefix="ATLAS_MCPGW_",
        env_file=_REPO_ENV,
        extra="ignore",
        populate_by_name=True,
    )

    # ══════════════════════════════════════════ 部署配置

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

    # ══════════════════════════════════════════ 系统参数（应用配置）
    #   ★ 发现超时、工具定义重拉间隔、立即刷新最小间隔在 params.py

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

    # ── 用户中心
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

    # ── 密钥管理服务 KMS（c4-model/kms/design-kms.html 接入 4）：上游凭据、智能体 Key 原文
    #    交它加解密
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

    # ── 智能体 Key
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
        """客户端类型 → 能操作它的应用（client_key.types 里逗号隔开的应用编码拆开）。"""
        return {
            t: [a.strip() for a in apps.split(",") if a.strip()]
            for t, apps in self.client_types.items()
        }


@lru_cache
def get_settings() -> GatewaySettings:
    return GatewaySettings()
