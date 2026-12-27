from __future__ import annotations

from functools import lru_cache

from atlas_appconfig import code_default, param
from atlas_netguard import LOCAL_NETWORKS
from atlas_servicekit import ServiceSettings
from pydantic import Field, SecretStr
from pydantic_settings import SettingsConfigDict

__all__ = ["CodeRepoSettings", "get_settings"]


class CodeRepoSettings(ServiceSettings):
    config_name = "coderepo"
    model_config = SettingsConfigDict(env_prefix="ATLAS_CODEREPO_")

    http_port: int = 8120

    #: 独立库：只有实例（cr_instance）和账号对应（cr_account）
    database_url: str = "postgresql+asyncpg://atlas:atlas@localhost:5433/atlas_coderepo"
    cors_origins: list[str] = Field(default_factory=list)
    #: 运营接口（/ops/v1）的签名密钥，和运营中心里登记本服务时的一致。空 = 没启用（一律 403）
    ops_api_key: SecretStr | None = None

    #: 平台自己的网段（集群 Pod / Service 网段、节点地址）：代码托管实例的地址落在里面一律拒绝。
    #: 部署时注入（deploy/local/apply.sh 从集群探测）；系统参数 host.allowed_networks 可开例外
    platform_networks: list[str] = Field(default_factory=list)

    #: 「代码仓库实例」数据编码：按单个实例（数据 id = instance_uuid）或「全部实例」
    #: 授只读、读写、Owner
    uc_data_code: str = code_default("CodeRepoInstance")
    #: KMS 里的密钥编码（调用方 coderepo：加密、解密、换新；deploy/local/kms-keys.json 建）
    kms_key: str = code_default("coderepo.instance-credential")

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

    internal_caller: str = param(
        "atlas",
        name="internal.caller",
        restart=True,
        description="内部接口只收这个调用方（X-Caller-App）",
    )

    kms_url: str = param(
        "http://127.0.0.1:8110",
        name="kms.url",
        restart=True,
        description="KMS 的地址（只在集群内）",
    )

    host_timeout_s: float = param(
        15.0,
        name="host.timeout_s",
        restart=True,
        gt=0,
        description="调代码托管实例接口的超时（秒）",
    )
    host_denied_networks: list[str] = param(
        list(LOCAL_NETWORKS),
        name="host.denied_networks",
        restart=True,
        description=(
            "代码托管实例的地址还不能落在这些网段（默认是本机、链路本地）。集群 Pod / Service 网段"
            "和节点地址由部署注入、一律拒绝，不用写在这里"
        ),
    )
    host_allowed_networks: list[str] = param(
        [],
        name="host.allowed_networks",
        restart=True,
        description=(
            "例外：落在拒绝的网段里、但可以接入的代码托管实例"
            "（如部署在同一个集群里的 Gitea，写到 /32）"
        ),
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
