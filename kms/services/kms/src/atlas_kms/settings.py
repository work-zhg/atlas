from __future__ import annotations

import socket
from functools import lru_cache

from atlas_appconfig import param
from atlas_servicekit import ServiceSettings
from pydantic import SecretStr
from pydantic_settings import SettingsConfigDict

__all__ = ["KmsSettings", "get_settings"]


class KmsSettings(ServiceSettings):
    config_name = "kms"
    model_config = SettingsConfigDict(env_prefix="ATLAS_KMS_")

    http_port: int = 8110

    database_url: str = "postgresql+asyncpg://atlas:atlas@localhost:5433/atlas_kms"

    #: 一行一把：<编号>=<32 字节的 base64>，第一把是当前的（包新材料），其余只用来解旧的
    root_keys_file: str = "/var/run/kms/root-keys"
    #: 给页面看的来源说明
    root_keys_source: str = "K8s Secret atlas-kms-root"

    #: 运营接口（/ops/v1）的签名密钥，和运营中心里登记本服务时的一致。空 = 没启用（一律 403）
    ops_api_key: SecretStr | None = None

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
