"""模型管理平台的设置（环境变量前缀 ATLAS_MODELGW_），分两类（atlas_appconfig/live.py）：

    部署配置   运维管的、和安全有关的：连自己的库和 Redis、旧的本地主密钥、运营接口的密钥、
               出网代理、允许连的内网网段（防 SSRF）。来自配置文件 / K8s Secret
    系统参数   其余全部（param 字段）：用户中心、KMS 的地址，超时、重试，客户端类型，定时任务……
               值在应用配置里（params.py），运营中心「系统参数」改，管理平台和模型网关几秒内都生效
               （标了「重启生效」的要等重启）。★ 不从环境变量读；部署时的初始值见
               deploy/local/params/modelgateway.json

★ 上游厂商的 Key 不在这里：是账号上的密钥，在管理平台里登记、交 KMS 加密存。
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
    config_name = "modelgateway"
    model_config = SettingsConfigDict(
        env_prefix="ATLAS_MODELGW_",
        env_file=_REPO_ENV,
        extra="ignore",
        populate_by_name=True,
    )

    # ══════════════════════════════════════════ 部署配置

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

    # ══════════════════════════════════════════ 系统参数（应用配置）

    gateway_public_url: str = param(
        "",
        name="gateway.public_url",
        description=(
            "模型网关对外的地址（页面上的调用示例），一般是 Atlas 同一个域名的 /llm。"
            "空 = 还没对外开放"
        ),
    )

    # ── 用户中心
    uc_base_url: str = param(
        "http://127.0.0.1:8030",
        name="uc.base_url",
        restart=True,
        description="用户中心的地址（授权快照、私有模型的数据权限）",
    )
    uc_app_code: str = param(
        "model-gateway",
        name="uc.app_code",
        restart=True,
        description=(
            "本服务在用户中心的应用编码：内网调开放接口时写进 X-Caller-App，数据编码 Model"
            " 挂在它名下；也是管理平台调 KMS 的调用方"
        ),
    )
    perm_cache_ttl_s: float = param(
        30.0,
        name="uc.perm_cache_ttl_s",
        restart=True,
        ge=0,
        description="「用户能用哪些私有模型」缓存多久（秒）：收回授权最多滞后这么久",
    )
    perm_stale_max_s: float = param(
        3600.0,
        name="uc.perm_stale_max_s",
        restart=True,
        ge=0,
        description="用户中心不可用时，最多沿用多久以前的结果（秒）。超过就按暂时不可用处理",
    )
    authz_ttl_s: float = param(
        30.0,
        name="uc.authz_ttl_s",
        ge=0,
        description="管理接口的授权快照（操作码）缓存多久（秒）",
    )

    # ── 密钥管理服务 KMS（c4-model/kms/design-kms.html 接入 4）：账号密钥、客户端 Key 原文
    #    交它加解密
    kms_url: str = param(
        "http://127.0.0.1:8110",
        name="kms.url",
        restart=True,
        description="KMS 的地址（只在集群内）",
    )
    kms_gateway_caller: str = param(
        "llm",
        name="kms.gateway_caller",
        restart=True,
        description=(
            "模型网关进程调 KMS 时写的 X-Caller-App：KMS 上它只有 model.account 的解密"
            "（管理平台和命令行用 uc.app_code：加密、解密、换新）"
        ),
    )
    kms_rewrap_interval_s: float = param(
        86_400.0,
        name="kms.rewrap_interval_s",
        restart=True,
        ge=0,
        description="多久把旧版本加密的 KMS 密文换新一次（秒，KMS 每年轮换）。0 = 不跑",
    )

    # ── 客户端 Key
    client_types: dict[str, str] = param(
        {"Agent": "atlas", "Service": "atlas"},
        name="client_key.types",
        description=(
            "客户端类型 → 能创建、获取、删除这一类型 Key 的应用（用户中心应用编码，即"
            " X-Caller-App，几个用逗号隔开）。管理员在页面上可以给任何已登记的类型建 Key"
        ),
    )
    client_key_default_public: list[str] = param(
        ["Agent", "Service"],
        name="client_key.default_public",
        description=(
            "新建客户端 Key 时默认分配全部公有对话模型（那一刻的快照）的客户端类型；"
            "不在里面的等管理员分配"
        ),
    )

    # ── 模型网关的调用
    first_content_timeout_s: float = param(
        600.0,
        name="call.first_content_timeout_s",
        gt=0,
        description="等第一段内容的默认超时（秒，账号上可以单独设）。实测见过近 3 分钟才出第一个字",
    )
    total_first_content_timeout_s: float = param(
        0.0,
        name="call.total_first_content_timeout_s",
        ge=0,
        description=(
            "跨多次换线路等第一段内容的总上限（秒），防多条慢线路叠加挂死。0 = 单次超时的 1.5 倍"
        ),
    )
    idle_timeout_s: float = param(
        300.0,
        name="call.idle_timeout_s",
        gt=0,
        description="已经开始输出后，两段之间多久（秒）没有新内容算卡住",
    )
    keepalive_interval_s: float = param(
        15.0,
        name="call.keepalive_interval_s",
        gt=0,
        description="压着不发（提交点之前）时多久（秒）给调用方发一次保活注释",
    )
    max_attempts: int = param(
        4, name="call.max_attempts", ge=1, description="一次调用最多试几条线路"
    )
    drain_timeout_s: int = param(
        120,
        name="gateway.drain_timeout_s",
        restart=True,
        ge=0,
        description=(
            "发版时旧网关实例等手上的回答结束的上限（秒），超过的连接被断开。"
            "要小于 Pod 的 terminationGracePeriodSeconds"
        ),
    )
    config_check_interval_s: float = param(
        1.0,
        name="gateway.config_check_interval_s",
        restart=True,
        gt=0,
        description="网关最多多久（秒）看一次配置版本号（模型、线路、Key 改了以后多久生效）",
    )
    config_fallback_reload_s: float = param(
        30.0,
        name="gateway.config_fallback_reload_s",
        restart=True,
        gt=0,
        description="网关状态（Redis）不可用时，多久（秒）按时间重新加载一次配置",
    )
    key_negative_ttl_s: float = param(
        10.0,
        name="gateway.key_negative_ttl_s",
        restart=True,
        ge=0,
        description="认不出的 Key 记多久（秒），防止错 Key 打满库",
    )
    record_flush_interval_s: float = param(
        1.0,
        name="record.flush_interval_s",
        restart=True,
        gt=0,
        description="调用记录多久（秒）批量写一次库",
    )
    record_batch: int = param(
        200, name="record.batch", restart=True, ge=1, description="调用记录一批写多少条"
    )
    record_queue_max: int = param(
        20_000,
        name="record.queue_max",
        restart=True,
        ge=1,
        description="调用记录在内存里最多攒多少条（库写不进去时，超过的丢掉）",
    )

    # ── 定时任务（管理平台）
    account_check_interval_s: float = param(
        300.0,
        name="jobs.account_check_interval_s",
        restart=True,
        ge=0,
        description="多久（秒）检查一次异常账号、查一次余额。0 = 不跑",
    )
    key_refresh_interval_s: float = param(
        300.0,
        name="jobs.key_refresh_interval_s",
        restart=True,
        ge=0,
        description=(
            "多久（秒）重算一次用户 Key 的有效模型（用户中心那边的变化没有通知）。"
            "0 = 不跑（删旧的调用记录也跟着不跑）"
        ),
    )
    call_retention_months: int = param(
        6,
        name="record.retention_months",
        restart=True,
        ge=1,
        description="调用记录保留几个月（按月分区整块删）",
    )

    def client_type_apps(self) -> dict[str, list[str]]:
        """客户端类型 → 能操作它的应用（client_key.types 里逗号隔开的应用编码拆开）。"""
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
