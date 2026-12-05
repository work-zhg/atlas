"""代码仓库的设置（环境变量前缀 ATLAS_CODEREPO_）。"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

__all__ = ["CodeRepoSettings", "get_settings"]


def _repo_root() -> Path:
    here = Path(__file__).resolve()
    return next((p for p in here.parents if (p / "uv.lock").is_file()), here.parents[3])


_REPO_ENV = _repo_root() / ".env"


class CodeRepoSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="ATLAS_CODEREPO_", env_file=_REPO_ENV, extra="ignore"
    )

    #: 独立库：只有实例（cr_instance）和账号对应（cr_account）
    database_url: str = "postgresql+asyncpg://atlas:atlas@localhost:5433/atlas_coderepo"
    cors_origins: list[str] = []

    # ── 用户中心（身份与权限）────────────────────────────────────────
    uc_base_url: str = "http://127.0.0.1:8030"
    #: 本应用在用户中心的编码：调开放接口时 X-Caller-App 写它
    uc_app_code: str = "coderepo"
    #: 「代码仓库实例」数据编码：按单个实例（数据 id = instance_uuid）或「全部实例」
    #: 授只读、读写、Owner
    uc_data_code: str = "CodeRepoInstance"
    #: 授权快照缓存多久：收回实例权限最长这么久生效
    authz_ttl_s: float = 30.0
    #: 成员目录（人、数字员工及其所有者）按租户缓存多久
    directory_ttl_s: float = 300.0
    uc_timeout_s: float = 10.0

    # ── 内部接口 ───────────────────────────────────────────────────
    #: 内部接口只收这个调用方（X-Caller-App）
    internal_caller: str = "atlas"

    # ── KMS：实例凭据只以密文存 ───────────────────────────────────────
    kms_url: str = "http://atlas-kms.atlas-system.svc.cluster.local:8110"
    #: KMS 里的密钥编码（调用方 coderepo：加密、解密、换新）
    kms_key: str = "coderepo.instance-credential"

    # ── 代码托管实例 ────────────────────────────────────────────────
    #: 调实例接口的超时（秒）
    host_timeout_s: float = 15.0
    #: 现取实例全部账号时最多翻多少页（每页 100）：防止实例异常时无限翻页
    host_max_pages: int = 100

    #: 运营接口（/ops/v1）的签名密钥，和运营中心里登记本服务时的一致。空 = 没启用（一律 403）
    ops_api_key: SecretStr | None = None


@lru_cache
def get_settings() -> CodeRepoSettings:
    return CodeRepoSettings()
