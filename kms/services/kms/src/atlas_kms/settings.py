from __future__ import annotations

import socket
from functools import lru_cache

from atlas_appconfig import param
from atlas_servicekit import ServiceSettings
from pydantic import SecretStr
from pydantic_settings import SettingsConfigDict

from .i18n import t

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
        description=t("param.rotationDays"),
    )
    destroy_min_days: int = param(
        7, name="key.destroy_min_days", ge=1, description=t("param.destroyMinDays")
    )
    destroy_max_days: int = param(
        30, name="key.destroy_max_days", ge=1, description=t("param.destroyMaxDays")
    )

    max_plaintext: int = param(
        32 * 1024,
        name="crypto.max_plaintext",
        ge=1,
        description=t("param.maxPlaintext"),
    )

    audit_retention_days: int = param(
        180, name="audit.retention_days", ge=1, description=t("param.auditDays")
    )

    rotate_interval_s: float = param(
        3600.0,
        name="jobs.rotate_interval_s",
        restart=True,
        gt=0,
        description=t("param.rotationInterval"),
    )
    destroy_interval_s: float = param(
        3600.0,
        name="jobs.destroy_interval_s",
        restart=True,
        gt=0,
        description=t("param.destroyInterval"),
    )
    purge_interval_s: float = param(
        3600.0,
        name="jobs.purge_interval_s",
        restart=True,
        gt=0,
        description=t("param.auditInterval"),
    )

    @property
    def instance(self) -> str:
        return socket.gethostname()


@lru_cache
def get_settings() -> KmsSettings:
    return KmsSettings()
