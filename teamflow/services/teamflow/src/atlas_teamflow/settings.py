"""TeamFlow 的设置（环境变量前缀 ATLAS_TF_），分两类（atlas_appconfig/live.py）：

部署配置   运维管的、和安全有关的：连自己的库和 Redis、运营接口的密钥，本 Deployment 跑不跑
           投递器。来自配置文件 / K8s Secret
系统参数   其余（param 字段，和 params.py 里的 key 一起）：用户中心、Agent 平台的地址，缓存时间，
           后台任务的间隔。值在应用配置里，运营中心「系统参数」改。★ 不从环境变量读；部署时的
           初始值见 deploy/local/params/teamflow.json
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from atlas_appconfig import AppSettings, param
from pydantic import Field, SecretStr, field_validator
from pydantic_settings import SettingsConfigDict

__all__ = ["TFSettings", "get_settings"]


def _repo_root() -> Path:
    """仓库根：往上第一个有 uv.lock 的目录；装进镜像后找不到就退回 parents[3]。"""
    here = Path(__file__).resolve()
    return next((p for p in here.parents if (p / "uv.lock").is_file()), here.parents[3])


_REPO_ENV = _repo_root() / ".env"


class TFSettings(AppSettings):
    config_name = "teamflow"
    model_config = SettingsConfigDict(env_prefix="ATLAS_TF_", env_file=_REPO_ENV, extra="ignore")

    # ══════════════════════════════════════════ 部署配置

    #: TeamFlow 库：同一 PG 实例上的独立 database
    database_url: str = "postgresql+asyncpg://atlas:atlas@localhost:5433/atlas_teamflow"
    cors_origins: list[str] = Field(
        default_factory=lambda: ["http://localhost:3200", "http://127.0.0.1:3200"]
    )

    # ── 多实例协调：配置后经 Redis 广播唤醒和实时事件；空 = 单进程内存实现
    redis_url: str | None = None

    @field_validator("redis_url")
    @classmethod
    def _empty_is_none(cls, v: str | None) -> str | None:
        return v or None

    #: API 进程内是否跑投递器（收唤醒、扫描）。多实例下开着也安全（节点会话行锁）。
    #: 按 Deployment 分，所以是部署配置
    embedded_worker: bool = True

    # ── 运营接口（运营中心签名调用）
    ops_api_key: SecretStr | None = None

    # ══════════════════════════════════════════ 系统参数（应用配置）

    # ── 用户中心（开放接口；内网免令牌，X-Caller-App: teamflow）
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

    # ── Agent 平台（内网免令牌，X-Uid = 操作人 / 流程发起人，X-Caller-App: teamflow）
    atlas_base_url: str = param(
        "http://127.0.0.1:8000",
        name="atlas.base_url",
        restart=True,
        description="Agent 平台（Atlas）的地址：数字员工开会话、发消息",
    )

    # ── 后台任务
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


@lru_cache
def get_settings() -> TFSettings:
    return TFSettings()
