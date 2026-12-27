from __future__ import annotations

from functools import lru_cache

from atlas_appconfig import param
from atlas_servicekit import ServiceSettings
from pydantic import Field, SecretStr, field_validator
from pydantic_settings import SettingsConfigDict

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
        description="用户中心的地址（授权快照、团队、人员）",
    )
    authz_ttl_seconds: int = param(
        30,
        name="uc.authz_ttl_s",
        restart=True,
        ge=0,
        description="授权快照、团队级别在进程里缓存多久（秒）：收回权限最多滞后这么久",
    )

    atlas_base_url: str = param(
        "http://127.0.0.1:8000",
        name="atlas.base_url",
        restart=True,
        description="Agent 平台（Atlas）的地址：数字员工开会话、发消息",
    )

    dispatch_sweep_seconds: int = param(
        15,
        name="dispatch.sweep_interval_s",
        restart=True,
        ge=1,
        description="投递器多久（秒）扫描一次排着的指令、要取消的 run",
    )
    notify_seconds: int = param(
        10, name="notify.interval_s", restart=True, ge=1, description="通知器一轮的间隔（秒）"
    )
    agent_sync_seconds: int = param(
        60,
        name="agents.sync_interval_s",
        restart=True,
        ge=10,
        description="多久（秒）同步一次数字员工的名字、说明、能不能用：在智能体平台改了，最多滞后这么久",
    )


@lru_cache
def get_settings() -> TFSettings:
    return TFSettings()
