from __future__ import annotations

from functools import lru_cache

from atlas_appconfig import code_default, param
from atlas_netguard import LOCAL_NETWORKS
from atlas_servicekit import ServiceSettings
from pydantic import Field, SecretStr
from pydantic_settings import SettingsConfigDict

from .i18n import t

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
        description=t("params.userCenterUrl"),
    )
    uc_app_code: str = param(
        "coderepo",
        name="uc.app_code",
        restart=True,
        description=t("params.appCode"),
    )
    authz_ttl_s: float = param(
        30.0,
        name="uc.authz_ttl_s",
        restart=True,
        ge=0,
        description=t("params.snapshotCache"),
    )
    directory_ttl_s: float = param(
        30.0,
        name="uc.directory_ttl_s",
        restart=True,
        ge=0,
        description=t("params.directoryCache"),
    )
    uc_timeout_s: float = param(
        10.0, name="uc.timeout_s", restart=True, gt=0, description=t("params.userCenterTimeout")
    )

    internal_caller: str = param(
        "atlas",
        name="internal.caller",
        restart=True,
        description=t("params.internalCaller"),
    )

    uc_caller: str = param(
        "usercenter",
        name="internal.uc_caller",
        restart=True,
        description=t("params.provisionCaller"),
    )

    repo_callers: list[str] = param(
        ["wiki"],
        name="internal.repo_callers",
        restart=True,
        description=(t("params.repoCallers")),
    )
    repo_max_files: int = param(
        10_000,
        name="repo.max_files",
        restart=True,
        gt=0,
        description=t("params.maxFiles"),
    )
    repo_commit_max_bytes: int = param(
        8 * 1024 * 1024,
        name="repo.commit_max_bytes",
        restart=True,
        gt=0,
        description=t("params.commitBytes"),
    )

    repo_large_max_bytes: int = param(
        100 * 1024 * 1024,
        name="repo.large_max_bytes",
        restart=True,
        gt=0,
        description=t("params.largeBytes"),
    )
    repo_total_max_gb: int = param(
        10,
        name="repo.total_max_gb",
        restart=True,
        ge=0,
        description=t("params.totalGigabytes"),
    )

    push_callback_url: str = param(
        "",
        name="push.callback_url",
        restart=True,
        description=(t("params.hookUrl")),
    )
    push_targets: dict[str, str] = param(
        {"wiki": "http://127.0.0.1:8180/internal/v1/pushes"},
        name="push.targets",
        restart=True,
        description=t("params.pushTargets"),
    )

    platform_gitea_url: str = param(
        "",
        name="platform_gitea.url",
        restart=True,
        description=(t("params.platformUrl")),
    )
    platform_gitea_mail_domain: str = param(
        "users.atlas.internal",
        name="platform_gitea.mail_domain",
        restart=True,
        description=t("params.platformMailDomain"),
    )

    kms_url: str = param(
        "http://127.0.0.1:8110",
        name="kms.url",
        restart=True,
        description=t("params.kmsUrl"),
    )

    host_timeout_s: float = param(
        15.0,
        name="host.timeout_s",
        restart=True,
        gt=0,
        description=t("params.hostTimeout"),
    )
    host_denied_networks: list[str] = param(
        list(LOCAL_NETWORKS),
        name="host.denied_networks",
        restart=True,
        description=(t("params.deniedNetworks")),
    )
    host_allowed_networks: list[str] = param(
        [],
        name="host.allowed_networks",
        restart=True,
        description=(t("params.allowedNetworks")),
    )
    host_max_pages: int = param(
        100,
        name="host.max_pages",
        restart=True,
        ge=1,
        description=t("params.maxPages"),
    )


@lru_cache
def get_settings() -> CodeRepoSettings:
    return CodeRepoSettings()
