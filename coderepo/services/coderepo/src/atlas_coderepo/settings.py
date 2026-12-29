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
    #: 平台 Gitea 的管理员令牌（部署 Secret）：给每家企业建组织、建账号、分配令牌
    platform_gitea_token: SecretStr | None = None

    #: 推送通知的签名密钥（部署 Secret）：每个仓库的密钥由它算出来。空 = 不登记、不收推送通知
    push_key: SecretStr | None = None

    #: KMS 里的密钥编码（调用方 coderepo：加密、解密、换新；deploy/local/kms-keys.json 建）
    kms_key: str = code_default("coderepo.instance-credential")

    #: 同上，加密平台给每个账号分配的访问令牌
    kms_account_key: str = code_default("coderepo.account-token")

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
        30.0,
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

    uc_caller: str = param(
        "usercenter",
        name="internal.uc_caller",
        restart=True,
        description="开通 Git 账号的内部接口只收这个调用方（X-Caller-App）",
    )

    repo_callers: list[str] = param(
        ["wiki"],
        name="internal.repo_callers",
        restart=True,
        description=(
            "读写仓库的内部接口只收这些调用方（X-Caller-App）；每个调用方只看得到自己登记的仓库"
        ),
    )
    repo_max_files: int = param(
        10_000,
        name="repo.max_files",
        restart=True,
        gt=0,
        description="一个仓库最多多少个文件：超过的不给目录，避免一次读太久",
    )
    repo_commit_max_bytes: int = param(
        8 * 1024 * 1024,
        name="repo.commit_max_bytes",
        restart=True,
        gt=0,
        description="一次提交里文件内容加起来最多多少字节",
    )

    repo_large_max_bytes: int = param(
        100 * 1024 * 1024,
        name="repo.large_max_bytes",
        restart=True,
        gt=0,
        description="用 Git LFS 存的单个大文件最多多少字节",
    )
    repo_total_max_gb: int = param(
        10,
        name="repo.total_max_gb",
        restart=True,
        ge=0,
        description="一家企业在平台 Gitea 上的仓库一共最多多少 GB，写入前检查；0 = 不限",
    )

    push_callback_url: str = param(
        "",
        name="push.callback_url",
        restart=True,
        description=(
            "代码托管实例把推送通知发到这个地址（本服务的地址，要从实例那边连得到）。"
            "空 = 不登记，用仓库的系统要自己来问有没有新提交"
        ),
    )
    push_targets: dict[str, str] = param(
        {"wiki": "http://127.0.0.1:8180/internal/v1/pushes"},
        name="push.targets",
        restart=True,
        description="收到推送通知以后转给谁：登记仓库的系统 → 它的接收地址（集群内）",
    )

    platform_gitea_url: str = param(
        "",
        name="platform_gitea.url",
        restart=True,
        description=(
            "平台提供给各企业共用的 Gitea 的地址（https://…）：新建用户时在这里开通账号、分配令牌。"
            "空 = 没有，不开通"
        ),
    )
    platform_gitea_mail_domain: str = param(
        "users.atlas.internal",
        name="platform_gitea.mail_domain",
        restart=True,
        description="平台 Gitea 上账号的邮箱域名：不用真实邮箱，同一台 Gitea 里邮箱不能重复",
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
