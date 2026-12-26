from __future__ import annotations

import socket
from functools import lru_cache

from atlas_appconfig import code_default, param
from atlas_servicekit import ServiceSettings
from pydantic import Field
from pydantic_settings import SettingsConfigDict

__all__ = ["KmsSettings", "get_settings"]


class KmsSettings(ServiceSettings):
    config_name = "kms"
    model_config = SettingsConfigDict(env_prefix="ATLAS_KMS_")

    http_port: int = 8110

    database_url: str = "postgresql+asyncpg://atlas:atlas@localhost:5433/atlas_kms"
    cors_origins: list[str] = Field(default_factory=list)

    #: 一行一把：<编号>=<32 字节的 base64>，第一把是当前的（包新材料），其余只用来解旧的
    root_keys_file: str = "/var/run/kms/root-keys"
    #: 给页面看的来源说明
    root_keys_source: str = "K8s Secret atlas-kms-root"

    #: 「密钥」的数据编码：按单把密钥（数据 id = key_uuid）或「全部密钥」授只读、读写、Owner
    uc_data_code: str = code_default("KmsKey")
    #: 看审计的操作码
    audit_operation: str = code_default("kms:audit")

    rotation_days: int = param(
        365,
        name="key.rotation_days",
        ge=1,
        description="自动轮换周期（天），对全部密钥生效",
    )
    destroy_min_days: int = param(
        7, name="key.destroy_min_days", ge=1, description="销毁等待期下限（天）"
    )
    destroy_max_days: int = param(
        30, name="key.destroy_max_days", ge=1, description="销毁等待期上限（天）"
    )

    max_plaintext: int = param(
        32 * 1024,
        name="crypto.max_plaintext",
        ge=1,
        description="直接加解密的明文上限（字节）",
    )

    audit_retention_days: int = param(
        180, name="audit.retention_days", ge=1, description="审计记录保留天数"
    )

    uc_base_url: str = param(
        "http://127.0.0.1:8030",
        name="uc.base_url",
        restart=True,
        description="用户中心的地址（管理员的授权快照）",
    )
    uc_app_code: str = param(
        "kms",
        name="uc.app_code",
        restart=True,
        description="KMS 在用户中心的应用编码（仅系统租户的应用）：调开放接口时 X-Caller-App 写它",
    )
    authz_cache_s: float = param(
        30.0,
        name="uc.authz_cache_s",
        restart=True,
        ge=0,
        description="管理员权限的缓存时间（秒）",
    )
    uc_timeout_s: float = param(
        10.0, name="uc.timeout_s", restart=True, gt=0, description="调用户中心的超时（秒）"
    )

    rotate_interval_s: float = param(
        3600.0,
        name="jobs.rotate_interval_s",
        restart=True,
        gt=0,
        description="检查待轮换密钥的间隔（秒）",
    )
    destroy_interval_s: float = param(
        3600.0,
        name="jobs.destroy_interval_s",
        restart=True,
        gt=0,
        description="检查待销毁版本的间隔（秒）",
    )
    purge_interval_s: float = param(
        3600.0,
        name="jobs.purge_interval_s",
        restart=True,
        gt=0,
        description="清理审计记录的间隔（秒）",
    )

    @property
    def instance(self) -> str:
        return socket.gethostname()


@lru_cache
def get_settings() -> KmsSettings:
    return KmsSettings()
