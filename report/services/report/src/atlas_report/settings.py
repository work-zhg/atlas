"""报表平台的设置（环境变量前缀 ATLAS_REPORT_），分三类（atlas_appconfig/live.py）：

部署配置   运维管的、和安全有关的：连自己的库和 Redis、运营接口的密钥、平台自己的网段（分析库
           不能落在里面）。来自配置文件 / K8s Secret
代码里定的 在用户中心、KMS 里登记的编码（数据编码、操作码、密钥编码），跟着代码改
系统参数   其余（param 字段）：用户中心、KMS 的地址，超时、时区……值在应用配置里，运营中心
           「系统参数」改。★ 不从环境变量读；部署时的初始值见 deploy/local/params/report.json

★ 取数上限、默认超时、拒绝的网段这类按请求读的系统参数在 params.py（ParamSource）。
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Annotated
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from atlas_appconfig import AppSettings, code_default, param
from pydantic import AfterValidator, Field, SecretStr
from pydantic_settings import SettingsConfigDict

from .access.catalog import ReportCatalog

__all__ = ["ReportSettings", "get_settings"]


def _repo_root() -> Path:
    here = Path(__file__).resolve()
    return next((p for p in here.parents if (p / "uv.lock").is_file()), here.parents[3])


_REPO_ENV = _repo_root() / ".env"


def _known_timezone(value: str) -> str:
    # 保存时就报错：写错的时区名不该等到看板取数时才失败
    try:
        ZoneInfo(value)
    except ZoneInfoNotFoundError as exc:  # 它是 KeyError，pydantic 只收 ValueError
        raise ValueError(f"未知的时区：{value}") from exc
    return value


class ReportSettings(AppSettings):
    config_name = "report"
    model_config = SettingsConfigDict(
        env_prefix="ATLAS_REPORT_", env_file=_REPO_ENV, extra="ignore"
    )

    # ══════════════════════════════════════════ 部署配置

    #: 元数据库：分析库连接、数据集、看板。分析库里的业务数据不复制进来
    database_url: str = "postgresql+asyncpg://atlas:atlas@localhost:5433/atlas_report"
    #: 取数结果缓存、查询合并、同时查询槽位、表结构缓存
    redis_url: str = "redis://localhost:6380/0"
    #: Redis 键的服务段：atlas:{redis_service}:t:{企业}:…（测试用别的值，不碰开发数据）
    redis_service: str = "report"
    cors_origins: list[str] = Field(default_factory=list)
    #: 平台自己的网段（集群 Pod / Service 网段、节点地址）：分析库地址落在里面一律拒绝。
    #: 部署时注入（deploy/local/apply.sh 从集群探测），不在代码里猜常见网段；
    #: 系统参数 conn.allowed_networks 可开例外。★ 防 SSRF 的安全边界，所以是部署配置
    platform_networks: list[str] = Field(default_factory=list)
    #: 运营接口（/ops/v1）的签名密钥，和运营中心里登记本服务时的一致。空 = 没启用（一律 403）
    ops_api_key: SecretStr | None = None

    #: 平台里能给企业登记分析库连接的系统，每个一把签名密钥（JSON：{"dataplatform": "…"}）。
    #: 这把密钥只能登记和撤销自己名下的连接（api/provided.py），进不了别的运营接口。空 = 没启用
    provider_keys: dict[str, SecretStr] = Field(default_factory=dict)

    # ══════════════════════════════════════════ 代码里定的（不从环境变量读）

    #: 「报表数据集」数据编码：只有私有数据集登记成它的数据对象
    uc_data_code: str = code_default(ReportCatalog.DATA_TYPE)
    #: 报表管理员的操作码
    manage_operation: str = code_default(ReportCatalog.OP_MANAGE)
    #: KMS 里的密钥编码（调用方 report：加密、解密、换新；deploy/local/kms-keys.json 建）
    kms_key: str = code_default("report.connection-password")

    # ══════════════════════════════════════════ 系统参数（应用配置）

    # ── 用户中心（身份与权限）
    uc_base_url: str = param(
        "http://127.0.0.1:8030",
        name="uc.base_url",
        restart=True,
        description="用户中心的地址（授权快照、私有数据集的数据权限）",
    )
    uc_app_code: str = param(
        "report",
        name="uc.app_code",
        restart=True,
        description="本应用在用户中心的编码：调开放接口、KMS 时 X-Caller-App 写它",
    )
    authz_ttl_s: float = param(
        30.0,
        name="uc.authz_ttl_s",
        restart=True,
        ge=0,
        description="授权快照缓存多久（秒）：授权、收回最多这么久生效",
    )
    uc_timeout_s: float = param(
        10.0, name="uc.timeout_s", restart=True, gt=0, description="调用户中心的超时（秒）"
    )

    # ── KMS：分析库的密码只以密文存
    kms_url: str = param(
        "http://atlas-kms.atlas-system.svc.cluster.local:8110",
        name="kms.url",
        restart=True,
        description="KMS 的地址（只在集群内）",
    )

    timezone: Annotated[str, AfterValidator(_known_timezone)] = param(
        "Asia/Shanghai",
        name="dashboard.timezone",
        description="看板时间筛选「今年」「近 12 个月」按哪个时区算（IANA 时区名）",
    )
    schema_check_every_s: float = param(
        600.0,
        name="schema_check.interval_s",
        restart=True,
        ge=0,
        description=(
            "表结构核对任务多久跑一轮（秒；每个数据集多久核对一次是 schema_check.due_minutes）。"
            "0 = 不跑"
        ),
    )


@lru_cache
def get_settings() -> ReportSettings:
    return ReportSettings()
