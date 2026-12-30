from __future__ import annotations

from functools import lru_cache

from atlas_appconfig import param
from atlas_servicekit import ServiceSettings
from pydantic import Field, SecretStr, field_validator
from pydantic_settings import SettingsConfigDict

from .i18n import t

__all__ = ["TFSettings", "get_settings"]


class TFSettings(ServiceSettings):
    config_name = "teamflow"
    model_config = SettingsConfigDict(env_prefix="ATLAS_TF_")

    http_port: int = 8040

    #: TeamFlow 库：同一 PG 实例上的独立 database
    database_url: str = "postgresql+asyncpg://atlas:atlas@localhost:5433/atlas_teamflow"
    cors_origins: list[str] = Field(
        default_factory=lambda: ["http://localhost:3200", "http://127.0.0.1:3200"]
    )

    redis_url: str | None = None

    @field_validator("redis_url")
    @classmethod
    def _empty_is_none(cls, v: str | None) -> str | None:
        return v or None

    #: API 进程内是否跑投递器（收唤醒、扫描）。多实例下开着也安全（节点会话行锁）。
    #: 按 Deployment 分，所以是部署配置
    embedded_worker: bool = True

    ops_api_key: SecretStr | None = None

    uc_base_url: str = param(
        "http://127.0.0.1:8030",
        name="uc.base_url",
        restart=True,
        description=t("param.ucUrl"),
    )
    authz_ttl_seconds: int = param(
        30,
        name="uc.authz_ttl_s",
        restart=True,
        ge=0,
        description=t("param.accessTtl"),
    )

    atlas_base_url: str = param(
        "http://127.0.0.1:8000",
        name="atlas.base_url",
        restart=True,
        description=t("param.agentUrl"),
    )

    web_base_url: str = param("", name="web.base_url", description=t("param.webUrl"))

    dispatch_sweep_seconds: int = param(
        15,
        name="dispatch.sweep_interval_s",
        restart=True,
        ge=1,
        description=t("param.dispatchSweep"),
    )
    notify_seconds: int = param(
        10, name="notify.interval_s", restart=True, ge=1, description=t("param.notifyEvery")
    )
    agent_sync_seconds: int = param(
        60,
        name="agents.sync_interval_s",
        restart=True,
        ge=10,
        description=t("param.agentSync"),
    )


@lru_cache
def get_settings() -> TFSettings:
    return TFSettings()
