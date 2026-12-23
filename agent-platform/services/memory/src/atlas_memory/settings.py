"""记忆服务的设置（环境变量前缀 ATLAS_MEMORY_），分两类（atlas_appconfig/live.py）：

部署配置   运维管的、和安全有关的：连自己的库、运营接口的密钥。来自配置文件 / K8s Secret
系统参数   其余（param 字段）：用户中心的地址、缓存时间、输入上限。值在应用配置里，运营中心
           「系统参数」改。★ 不从环境变量读；部署时的初始值见 deploy/local/params/memory.json
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from atlas_appconfig import AppSettings, param
from pydantic import SecretStr
from pydantic_settings import SettingsConfigDict

__all__ = ["MemorySettings", "get_settings"]


def _repo_root() -> Path:
    """仓库根：往上第一个有 uv.lock 的目录。装进镜像后找不到，退回 parents[3]。"""
    here = Path(__file__).resolve()
    return next((p for p in here.parents if (p / "uv.lock").is_file()), here.parents[3])


_REPO_ENV = _repo_root() / ".env"


class MemorySettings(AppSettings):
    config_name = "memory"
    model_config = SettingsConfigDict(
        env_prefix="ATLAS_MEMORY_",
        env_file=_REPO_ENV,
        extra="ignore",
        populate_by_name=True,
    )

    # ══════════════════════════════════════════ 部署配置

    #: 记忆库：同一 PG 实例上的独立 database。★ 用 localhost（同 atlas_skill 的说明）
    database_url: str = "postgresql+asyncpg://atlas:atlas@localhost:5433/atlas_memory"
    #: 运营接口（/ops/v1）的签名密钥，和运营中心里登记本服务时的一致。空 = 没启用（一律 403）
    ops_api_key: SecretStr | None = None

    # ══════════════════════════════════════════ 系统参数（应用配置）

    # ── 用户中心（数据权限 §3.7、作用域管理的操作码）
    uc_base_url: str = param(
        "http://127.0.0.1:8030",
        name="uc.base_url",
        restart=True,
        description="用户中心的地址（数据权限、授权快照）",
    )
    uc_app_code: str = param(
        "memory",
        name="uc.app_code",
        restart=True,
        description=(
            "本服务在用户中心的应用编码：调开放接口时写进 X-Caller-App，数据编码挂在它名下"
        ),
    )
    perm_cache_ttl_s: float = param(
        30.0,
        name="uc.perm_cache_ttl_s",
        restart=True,
        ge=0,
        description="数据权限校验结果缓存多久（秒；只缓存有权限的）：授权收回最多滞后这么久",
    )
    authz_ttl_s: float = param(
        30.0,
        name="uc.authz_ttl_s",
        ge=0,
        description="「这个人在这个租户里」的核对结果缓存多久（秒）",
    )

    # ── 输入上限
    entry_max_chars: int = param(
        4_000,
        name="entry.max_chars",
        ge=1,
        description=(
            "单条条目最多多少字。不是主题大小上限（那个归调用方）：只防一次写进一整篇文档"
        ),
    )
    write_max_removes: int = param(
        50, name="write.max_removes", ge=1, description="一次写入最多删除几条"
    )


@lru_cache
def get_settings() -> MemorySettings:
    return MemorySettings()
