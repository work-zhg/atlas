from __future__ import annotations

from functools import lru_cache

from atlas_appconfig import code_default, param
from atlas_servicekit import ServiceSettings
from pydantic import BaseModel, Field, SecretStr
from pydantic_settings import SettingsConfigDict

__all__ = ["MessageSettings", "SystemEntry", "get_settings"]


class SystemEntry(BaseModel):
    code: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=64)
    receive_url: str | None = Field(default=None, pattern=r"^https?://")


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
        description="用户中心的地址（授权快照）",
    )
    uc_app_code: str = param(
        "message",
        name="uc.app_code",
        restart=True,
        description="本应用在用户中心的编码：调别的服务时 X-Caller-App 写它",
    )
    authz_ttl_s: float = param(
        30.0,
        name="uc.authz_ttl_s",
        restart=True,
        ge=0,
        description="授权快照缓存多久（秒）：授权、收回最多这么久生效",
    )
    kms_url: str = param(
        "http://127.0.0.1:8110",
        name="kms.url",
        restart=True,
        description="KMS 的地址（只在集群内）：机器人的凭据只以密文存",
    )
    accounts_url: str = param(
        "http://localhost:3700/message-ui",
        name="accounts.url",
        description="「我的渠道账号」页面的地址：没验证过的人发消息时，回给他去哪里拿验证码",
    )
    code_ttl_s: int = param(
        600, name="verify.code_ttl_s", ge=60, le=3600, description="验证码多久过期（秒）"
    )
    code_max_wrong: int = param(
        5,
        name="verify.max_wrong",
        ge=1,
        description="同一个渠道账号连续输错几次就先不收（到验证码的过期时间后恢复）",
    )
    hold_hours: int = param(
        24,
        name="verify.hold_hours",
        ge=1,
        description="没验证过的人发来的话留多久（小时）：这期间验证通过就自动交给所属系统",
    )
    raw_days: int = param(
        7, name="retention.content_days", ge=1, description="收发的正文留几天，之后清空只留记录"
    )
    record_days: int = param(
        180, name="retention.record_days", ge=1, description="收发记录留几天，之后删除"
    )
    delivery_timeout_s: float = param(
        5.0,
        name="delivery.timeout_s",
        gt=0,
        description="投递给所属系统时等多久（秒）：没答「收下了」就稍后再送",
    )
    dingtalk_text_limit: int = param(
        4000,
        name="dingtalk.text_limit",
        ge=200,
        description="钉钉一条消息最多多少个字，更长的按段落拆成几条",
    )
    dingtalk_stream_interval_s: float = param(
        2.0,
        name="dingtalk.stream_interval_s",
        ge=0.5,
        le=30,
        description="AI 卡片多久更新一次（秒）：每次更新调一次钉钉接口，可能计入企业每月的调用额度",
    )
    match_hours: int = param(
        24,
        name="match.keep_hours",
        ge=1,
        description=(
            "按手机号找到的渠道账号用多久（小时），过了重新找：员工停用、换手机号最多这么久后生效"
        ),
    )
    channel_timeout_s: float = param(
        10.0,
        name="channel.timeout_s",
        restart=True,
        gt=0,
        description="调渠道接口的超时（秒）",
    )


@lru_cache
def get_settings() -> MessageSettings:
    return MessageSettings()
