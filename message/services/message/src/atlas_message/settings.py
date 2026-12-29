from __future__ import annotations

from functools import lru_cache

from atlas_appconfig import code_default, param
from atlas_base import Versions
from atlas_servicekit import ServiceSettings
from pydantic import BaseModel, Field, SecretStr
from pydantic_settings import SettingsConfigDict

from .i18n import t

__all__ = ["MessageSettings", "SystemEntry", "get_settings"]


class SystemEntry(BaseModel):
    code: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=64)
    translations: dict[str, str] = Field(default_factory=dict)
    receive_url: str | None = Field(default=None, pattern=r"^https?://")

    @property
    def title(self) -> str:
        return Versions(self.name, self.translations)


class MessageSettings(ServiceSettings):
    config_name = "message"
    model_config = SettingsConfigDict(env_prefix="ATLAS_MESSAGE_")

    http_port: int = 8170
    database_url: str = "postgresql+asyncpg://atlas:atlas@localhost:5433/atlas_message"
    #: 验证码、长连接在线、唤醒通知
    redis_url: str = "redis://localhost:6380/0"
    #: Redis 键的服务段（测试用别的值，不碰开发数据）
    redis_service: str = "message"
    cors_origins: list[str] = Field(default_factory=list)
    #: 运营接口（/ops/v1）的签名密钥，和运营中心里登记本服务时的一致。空 = 没启用（一律 403）
    ops_api_key: SecretStr | None = None
    #: 能来调的系统；只发通知、不收消息的不写 receive_url。
    #: ★ 接一个系统要改两边的代码，本来就要发版，所以放部署配置、不放页面
    systems: list[SystemEntry] = Field(default_factory=list)

    #: 管理员的操作码：看全部机器人，停用、启用
    manage_operation: str = code_default("message:manage")
    #: KMS 里的密钥编码（deploy/local/kms-keys.json 建）
    kms_key: str = code_default("message.bot-credential")

    uc_base_url: str = param(
        "http://127.0.0.1:8030",
        name="uc.base_url",
        restart=True,
        description=t("param.ucUrl"),
    )
    uc_app_code: str = param(
        "message",
        name="uc.app_code",
        restart=True,
        description=t("param.ucAppCode"),
    )
    authz_ttl_s: float = param(
        30.0,
        name="uc.authz_ttl_s",
        restart=True,
        ge=0,
        description=t("param.authzTtl"),
    )
    kms_url: str = param(
        "http://127.0.0.1:8110",
        name="kms.url",
        restart=True,
        description=t("param.kmsUrl"),
    )
    accounts_url: str = param(
        "http://localhost:3700/message-ui",
        name="accounts.url",
        description=t("param.accountsUrl"),
    )
    code_ttl_s: int = param(
        600, name="verify.code_ttl_s", ge=60, le=3600, description=t("param.codeTtl")
    )
    code_max_wrong: int = param(
        5,
        name="verify.max_wrong",
        ge=1,
        description=t("param.codeMaxWrong"),
    )
    hold_hours: int = param(
        24,
        name="verify.hold_hours",
        ge=1,
        description=t("param.holdHours"),
    )
    raw_days: int = param(7, name="retention.content_days", ge=1, description=t("param.rawDays"))
    record_days: int = param(
        180, name="retention.record_days", ge=1, description=t("param.recordDays")
    )
    delivery_timeout_s: float = param(
        5.0,
        name="delivery.timeout_s",
        gt=0,
        description=t("param.deliverTimeout"),
    )
    dingtalk_text_limit: int = param(
        4000,
        name="dingtalk.text_limit",
        ge=200,
        description=t("param.dingtalkLimit"),
    )
    dingtalk_stream_interval_s: float = param(
        2.0,
        name="dingtalk.stream_interval_s",
        ge=0.5,
        le=30,
        description=t("param.liveInterval"),
    )
    match_hours: int = param(
        24,
        name="match.keep_hours",
        ge=1,
        description=(t("param.matchHours")),
    )
    channel_timeout_s: float = param(
        10.0,
        name="channel.timeout_s",
        restart=True,
        gt=0,
        description=t("param.channelTimeout"),
    )


@lru_cache
def get_settings() -> MessageSettings:
    return MessageSettings()
