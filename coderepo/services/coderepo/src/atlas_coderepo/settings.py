"""代码仓库的设置（环境变量前缀 ATLAS_CODEREPO_），分三类（atlas_appconfig/live.py）：

部署配置   运维管的、和安全有关的：连自己的库、运营接口的密钥。来自配置文件 / K8s Secret
代码里定的 在用户中心、KMS 里登记的编码（数据编码、密钥编码），跟着代码改
系统参数   其余（param 字段）：用户中心、KMS 的地址，超时、缓存时间……值在应用配置里，运营中心
           「系统参数」改。★ 不从环境变量读；部署时的初始值见 deploy/local/params/coderepo.json
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from atlas_appconfig import AppSettings, code_default, param
from pydantic import Field, SecretStr
from pydantic_settings import SettingsConfigDict

__all__ = ["CodeRepoSettings", "get_settings"]


def _repo_root() -> Path:
    here = Path(__file__).resolve()
    return next((p for p in here.parents if (p / "uv.lock").is_file()), here.parents[3])


_REPO_ENV = _repo_root() / ".env"


class CodeRepoSettings(AppSettings):
    config_name = "coderepo"
    model_config = SettingsConfigDict(
        env_prefix="ATLAS_CODEREPO_", env_file=_REPO_ENV, extra="ignore"
    )

    # ══════════════════════════════════════════ 部署配置

    #: 独立库：只有实例（cr_instance）和账号对应（cr_account）
    database_url: str = "postgresql+asyncpg://atlas:atlas@localhost:5433/atlas_coderepo"
    cors_origins: list[str] = Field(default_factory=list)
    #: 运营接口（/ops/v1）的签名密钥，和运营中心里登记本服务时的一致。空 = 没启用（一律 403）
    ops_api_key: SecretStr | None = None

    # ══════════════════════════════════════════ 代码里定的（不从环境变量读）

    #: 「代码仓库实例」数据编码：按单个实例（数据 id = instance_uuid）或「全部实例」
    #: 授只读、读写、Owner
    uc_data_code: str = code_default("CodeRepoInstance")
    #: KMS 里的密钥编码（调用方 coderepo：加密、解密、换新；deploy/local/kms-keys.json 建）
    kms_key: str = code_default("coderepo.instance-credential")

    # ══════════════════════════════════════════ 系统参数（应用配置）

    # ── 用户中心（身份与权限）
    uc_base_url: str = param(
        "http://127.0.0.1:8030",
        name="uc.base_url",
        restart=True,
        description="用户中心的地址（授权快照、实例的数据权限、成员目录）",
    )
    uc_app_code: str = param(
        "coderepo",
        name="uc.app_code",
        restart=True,
        description="本应用在用户中心的编码：调开放接口、KMS 时 X-Caller-App 写它",
    )
    authz_ttl_s: float = param(
        30.0,
        name="uc.authz_ttl_s",
        restart=True,
        ge=0,
        description="授权快照缓存多久（秒）：收回实例权限最长这么久生效",
    )
    directory_ttl_s: float = param(
        300.0,
        name="uc.directory_ttl_s",
        restart=True,
        ge=0,
        description="成员目录（人、数字员工及其所有者）按租户缓存多久（秒）",
    )
    uc_timeout_s: float = param(
        10.0, name="uc.timeout_s", restart=True, gt=0, description="调用户中心的超时（秒）"
    )

    # ── 内部接口
    internal_caller: str = param(
        "atlas",
        name="internal.caller",
        restart=True,
        description="内部接口只收这个调用方（X-Caller-App）",
    )

    # ── KMS：实例凭据只以密文存
    kms_url: str = param(
        "http://atlas-kms.atlas-system.svc.cluster.local:8110",
        name="kms.url",
        restart=True,
        description="KMS 的地址（只在集群内）",
    )

    # ── 代码托管实例
    host_timeout_s: float = param(
        15.0,
        name="host.timeout_s",
        restart=True,
        gt=0,
        description="调代码托管实例接口的超时（秒）",
    )
    host_max_pages: int = param(
        100,
        name="host.max_pages",
        restart=True,
        ge=1,
        description="现取实例全部账号时最多翻多少页（每页 100）：防止实例异常时无限翻页",
    )


@lru_cache
def get_settings() -> CodeRepoSettings:
    return CodeRepoSettings()
