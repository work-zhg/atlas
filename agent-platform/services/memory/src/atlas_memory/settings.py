from __future__ import annotations

from functools import lru_cache

from atlas_appconfig import param
from atlas_servicekit import ServiceSettings
from pydantic import SecretStr
from pydantic_settings import SettingsConfigDict

from .i18n import t

__all__ = ["MemorySettings", "get_settings"]


class MemorySettings(ServiceSettings):
    config_name = "memory"
    model_config = SettingsConfigDict(env_prefix="ATLAS_MEMORY_", populate_by_name=True)

    http_port: int = 8060

    #: 记忆库：同一 PG 实例上的独立 database。★ 用 localhost（同 atlas_skill 的说明）
    database_url: str = "postgresql+asyncpg://atlas:atlas@localhost:5433/atlas_memory"
    #: 运营接口（/ops/v1）的签名密钥，和运营中心里登记本服务时的一致。空 = 没启用（一律 403）
    ops_api_key: SecretStr | None = None

    uc_base_url: str = param(
        "http://127.0.0.1:8030",
        name="uc.base_url",
        restart=True,
        description=t("param.usercenterUrl"),
    )
    uc_app_code: str = param(
        "memory",
        name="uc.app_code",
        restart=True,
        description=(t("param.appCode")),
    )
    perm_cache_ttl_s: float = param(
        30.0,
        name="uc.perm_cache_ttl_s",
        restart=True,
        ge=0,
        description=t("param.permissionTtl"),
    )
    authz_ttl_s: float = param(
        30.0,
        name="uc.authz_ttl_s",
        ge=0,
        description=t("param.membershipTtl"),
    )

    entry_max_chars: int = param(
        4_000,
        name="entry.max_chars",
        ge=1,
        description=(t("param.entryMaxChars")),
    )
    write_max_removes: int = param(
        50, name="write.max_removes", ge=1, description=t("param.maxRemoves")
    )


@lru_cache
def get_settings() -> MemorySettings:
    return MemorySettings()
