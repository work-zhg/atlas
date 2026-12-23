"""技能应用的设置，分两类（atlas_appconfig/live.py）：

    部署配置   运维管的、和安全有关的：连自己的库、对象存储（含口令）、运营接口的密钥。
               来自配置文件 / K8s Secret
    系统参数   其余（param 字段）：用户中心的地址、审查规则、技能包上限……值在应用配置里，运营中心
               「系统参数」改。★ 不从环境变量读；部署时的初始值见 deploy/local/params/skill.json

★ 对象存储与运行时共用同一组 `OSS_*` 变量名（AliasChoices）：本机开发只有一份
  .env，不必为同一个 MinIO 抄两遍。部署时可以用 `ATLAS_SKILL_OSS_*` 单独给一组
  凭据 —— 正式环境里只有本服务能写 `_skills/`，运行时只读（设计 §16）。
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from atlas_appconfig import AppSettings, param
from pydantic import AliasChoices, Field, SecretStr
from pydantic_settings import SettingsConfigDict

__all__ = ["SkillSettings", "get_settings"]


def _repo_root() -> Path:
    """仓库根：往上第一个有 uv.lock 的目录 —— 目录层级调整后不用改。
    装进镜像（site-packages）后找不到，退回原来的 parents[3]，行为不变。"""
    here = Path(__file__).resolve()
    return next((p for p in here.parents if (p / "uv.lock").is_file()), here.parents[3])


_REPO_ENV = _repo_root() / ".env"


def _alias(*names: str) -> AliasChoices:
    return AliasChoices(*names)


class SkillSettings(AppSettings):
    config_name = "skill"
    model_config = SettingsConfigDict(
        env_prefix="ATLAS_SKILL_",
        env_file=_REPO_ENV,
        extra="ignore",
        populate_by_name=True,
    )

    # ══════════════════════════════════════════ 部署配置

    #: 技能库。★ 与运行时库是同一实例上的**另一个 database**，互不访问（设计 §15）。
    #: ★ 用 localhost 而不是 127.0.0.1：本机 5433 上可能还有一个 brew 起的 Postgres
    #:   只监听 127.0.0.1，localhost 会先解析到 ::1，落在 docker 的 atlas-pg 上 ——
    #:   与运行时 .env 的 DATABASE_URL 同一个库实例。
    database_url: str = "postgresql+asyncpg://atlas:atlas@localhost:5433/atlas_skill"

    # ── 对象存储 ────────────────────────────────────────────────────────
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

    # ══════════════════════════════════════════ 系统参数（应用配置）

    # ── 认证（内网身份传递 §3；见 access/）：缺 X-Uid 一律 401；操作码按 X-Auth-Uid 取用户中心
    #    授权快照（没有免鉴权的模式）
    uc_base_url: str = param(
        "http://127.0.0.1:8030",
        name="uc.base_url",
        restart=True,
        description="用户中心的地址（授权快照）",
    )
    uc_app_code: str = param(
        "skill",
        name="uc.app_code",
        restart=True,
        description=(
            "本应用在用户中心的应用编码：调开放接口时 X-Caller-App 写它，操作码 skill:* 在它名下"
        ),
    )
    authz_ttl_s: float = param(
        30.0,
        name="uc.authz_ttl_s",
        restart=True,
        ge=0,
        description="授权快照缓存多久（秒）：权限收回最多滞后这么久",
    )
    allow_self_review: bool = param(
        False,
        name="review.allow_self",
        description="允许上传人审查自己的技能。默认关（四眼原则，设计 §5.2）；单人开发时可以打开",
    )
    market_install_apps: list[str] = param(
        ["atlas"],
        name="market.install_apps",
        description=(
            "能经内部接口按清单从市场装技能的应用（X-Caller-App）：Atlas 开通新租户时按它的配置装"
        ),
    )

    # ── 技能包上限（设计 §6.2）
    skill_max_bytes: int = param(
        20 * 1024 * 1024, name="package.max_bytes", ge=1, description="一个技能包最大多少字节"
    )
    skill_max_files: int = param(
        500, name="package.max_files", ge=1, description="一个技能包最多多少个文件"
    )
    skill_max_file_bytes: int = param(
        5 * 1024 * 1024,
        name="package.max_file_bytes",
        ge=1,
        description="技能包里单个文件最大多少字节",
    )
    skill_description_max_chars: int = param(
        1024,
        name="package.description_max_chars",
        ge=1,
        description="技能描述（SKILL.md 的 description）最多多少字",
    )
    skill_similarity_warn: float = param(
        0.8,
        name="package.similarity_warn",
        ge=0,
        le=1,
        description="和已有技能的描述相似度超过它，检查结果里记一条提醒",
    )

    @property
    def storage_configured(self) -> bool:
        return bool(self.oss_bucket)


@lru_cache
def get_settings() -> SkillSettings:
    return SkillSettings()
