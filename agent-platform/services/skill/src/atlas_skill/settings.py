from __future__ import annotations

from functools import lru_cache
from typing import Literal

from atlas_appconfig import param
from atlas_servicekit import ServiceSettings
from pydantic import AliasChoices, Field, SecretStr
from pydantic_settings import SettingsConfigDict

from .i18n import t

__all__ = ["SkillSettings", "get_settings"]


def _alias(*names: str) -> AliasChoices:
    return AliasChoices(*names)


class SkillSettings(ServiceSettings):
    config_name = "skill"
    model_config = SettingsConfigDict(env_prefix="ATLAS_SKILL_", populate_by_name=True)

    http_port: int = 8020

    #: 技能库。★ 与运行时库是同一实例上的**另一个 database**，互不访问（设计 §15）。
    #: ★ 用 localhost 而不是 127.0.0.1：本机 5433 上可能还有一个 brew 起的 Postgres
    #:   只监听 127.0.0.1，localhost 会先解析到 ::1，落在 docker 的 atlas-pg 上 ——
    #:   与运行时 .env 的 DATABASE_URL 同一个库实例。
    database_url: str = "postgresql+asyncpg://atlas:atlas@localhost:5433/atlas_skill"

    oss_endpoint: str | None = Field(
        default=None, validation_alias=_alias("ATLAS_SKILL_OSS_ENDPOINT", "OSS_ENDPOINT")
    )
    oss_bucket: str | None = Field(
        default=None, validation_alias=_alias("ATLAS_SKILL_OSS_BUCKET", "OSS_BUCKET")
    )
    oss_access_key_id: SecretStr | None = Field(
        default=None,
        validation_alias=_alias("ATLAS_SKILL_OSS_ACCESS_KEY_ID", "OSS_ACCESS_KEY_ID"),
    )
    oss_access_key_secret: SecretStr | None = Field(
        default=None,
        validation_alias=_alias("ATLAS_SKILL_OSS_ACCESS_KEY_SECRET", "OSS_ACCESS_KEY_SECRET"),
    )
    oss_addressing_style: Literal["auto", "path", "virtual"] = Field(
        default="auto",
        validation_alias=_alias("ATLAS_SKILL_OSS_ADDRESSING_STYLE", "OSS_ADDRESSING_STYLE"),
    )
    oss_region: str = Field(
        default="us-east-1", validation_alias=_alias("ATLAS_SKILL_OSS_REGION", "OSS_REGION")
    )

    #: BFF 上线前管理页由浏览器直连（设计 §13.3）
    cors_origins: list[str] = Field(
        default_factory=lambda: ["http://localhost:3000", "http://127.0.0.1:3000"]
    )
    #: 运营接口（/ops/v1）的签名密钥，和运营中心里登记本服务时的一致。空 = 没启用（一律 403）
    ops_api_key: SecretStr | None = None

    uc_base_url: str = param(
        "http://127.0.0.1:8030",
        name="uc.base_url",
        restart=True,
        description=t("param.usercenterUrl"),
    )
    uc_app_code: str = param(
        "skill",
        name="uc.app_code",
        restart=True,
        description=(t("param.appCode")),
    )
    authz_ttl_s: float = param(
        30.0,
        name="uc.authz_ttl_s",
        restart=True,
        ge=0,
        description=t("param.snapshotTtl"),
    )
    model_platform_url: str = param(
        "",
        name="model.platform_url",
        restart=True,
        description=t("param.modelPlatformUrl"),
    )
    model_gateway_url: str = param(
        "",
        name="model.gateway_url",
        restart=True,
        description=t("param.modelGatewayUrl"),
    )
    model_timeout_s: float = param(
        90.0,
        name="model.timeout_s",
        restart=True,
        ge=1,
        description=t("param.modelTimeout"),
    )
    market_install_apps: list[str] = param(
        ["atlas"],
        name="market.install_apps",
        description=(t("param.installApps")),
    )

    skill_max_bytes: int = param(
        20 * 1024 * 1024, name="package.max_bytes", ge=1, description=t("param.packageBytes")
    )
    skill_max_files: int = param(
        500, name="package.max_files", ge=1, description=t("param.packageFiles")
    )
    skill_max_file_bytes: int = param(
        5 * 1024 * 1024,
        name="package.max_file_bytes",
        ge=1,
        description=t("param.fileBytes"),
    )
    skill_description_max_chars: int = param(
        1024,
        name="package.description_max_chars",
        ge=1,
        description=t("param.descriptionMax"),
    )

    @property
    def storage_configured(self) -> bool:
        return bool(self.oss_bucket)

    def oss_login(self) -> tuple[str, str] | None:
        return self.login_pair("oss_access_key_id", "oss_access_key_secret")


@lru_cache
def get_settings() -> SkillSettings:
    return SkillSettings()
