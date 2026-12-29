from __future__ import annotations

import os
from functools import lru_cache

from atlas_appconfig import param
from atlas_servicekit import ServiceSettings
from pydantic import SecretStr
from pydantic_settings import SettingsConfigDict

from .i18n import t

__all__ = ["GatewaySettings", "get_settings"]


class GatewaySettings(ServiceSettings):
    config_name = "devicegw"
    model_config = SettingsConfigDict(env_prefix="ATLAS_DEVICEGW_")

    http_port: int = 8095

    #: 自己的库：只放系统参数（应用配置的表）。在线表、会话登记仍在 Redis
    database_url: str = "postgresql+asyncpg://atlas:atlas@localhost:5433/atlas_devicegw"
    #: 在线表、会话登记（多个实例共享）
    redis_url: str = "redis://localhost:6380/0"
    #: 本实例的内部地址：写进在线表，Agent 服务按它直接连设备所在的实例。
    #: 空 = 按 POD_IP（K8s 注入）+ 端口拼
    instance_url: str = ""
    #: Agent 服务连会话流时带的令牌（内网也校验一道）；空 = 不校验
    internal_token: str = ""
    #: 运营接口（/ops/v1）的签名密钥，和运营中心里登记本服务时的一致。空 = 没启用（一律 403）
    ops_api_key: SecretStr | None = None

    agent_url: str = param(
        "http://127.0.0.1:8000",
        name="agent.base_url",
        description=t("param.agentUrl"),
    )
    public_url: str = param(
        "http://127.0.0.1:8095",
        name="gateway.public_url",
        description=(t("param.publicUrl")),
    )
    min_connector_version: str = param(
        "1.0.0",
        name="connector.min_version",
        pattern=r"^\d+(\.\d+){0,2}$",
        description=t("param.minConnector"),
    )
    presence_ttl_s: int = param(
        90,
        name="presence.ttl_s",
        restart=True,
        ge=3,
        description=(t("param.presenceTtl")),
    )
    binding_ttl_s: int = param(
        7 * 24 * 3600,
        name="session.binding_ttl_s",
        restart=True,
        ge=60,
        description=t("param.sessionTtl"),
    )
    stall_s: float = param(
        30.0,
        name="link.stall_s",
        gt=0,
        description=t("param.stall"),
    )
    max_message_bytes: int = param(
        32 * 1024 * 1024,
        name="link.max_message_bytes",
        restart=True,
        ge=1024 * 1024,
        description=t("param.maxMessage"),
    )
    proxy_connect_timeout_s: float = param(
        10.0,
        name="proxy.connect_timeout_s",
        restart=True,
        gt=0,
        description=t("param.connectTimeout"),
    )

    def own_url(self) -> str:
        if self.instance_url:
            return self.instance_url.rstrip("/")
        # 读环境变量：Pod 自己的地址每次启动都不同，由 K8s 填进来，写不进配置文件
        ip = os.environ.get("POD_IP", "127.0.0.1")
        return f"http://{ip}:{self.http_port}"


@lru_cache
def get_settings() -> GatewaySettings:
    return GatewaySettings()
