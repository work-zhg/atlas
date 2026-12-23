"""设备网关的设置（环境变量前缀 ATLAS_DEVICEGW_），分两类（atlas_appconfig/live.py）：

部署配置   运维管的、和安全有关的：连自己的库和 Redis、内部令牌、运营接口的密钥、
           本 Pod 的地址。来自配置文件 / K8s Secret
系统参数   其余（param 字段）：Agent 服务的地址、对外地址、连接器最低版本、过期时间。
           值在应用配置里，运营中心「系统参数」改。★ 不从环境变量读；部署时的初始值见
           deploy/local/params/devicegw.json
"""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

from atlas_appconfig import AppSettings, param
from pydantic import SecretStr
from pydantic_settings import SettingsConfigDict

__all__ = ["GatewaySettings", "get_settings"]


def _repo_root() -> Path:
    """仓库根：往上第一个有 uv.lock 的目录。装进镜像后找不到，退回 parents[3]。"""
    here = Path(__file__).resolve()
    return next((p for p in here.parents if (p / "uv.lock").is_file()), here.parents[3])


class GatewaySettings(AppSettings):
    config_name = "devicegw"
    model_config = SettingsConfigDict(
        env_prefix="ATLAS_DEVICEGW_",
        env_file=_repo_root() / ".env",
        extra="ignore",
    )

    # ══════════════════════════════════════════ 部署配置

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

    http_port: int = 8095

    # ══════════════════════════════════════════ 系统参数（应用配置）

    agent_url: str = param(
        "http://127.0.0.1:8000",
        name="agent.base_url",
        description="Agent 服务的内部地址：核对配对码、设备令牌",
    )
    public_url: str = param(
        "http://127.0.0.1:8095",
        name="gateway.public_url",
        description=(
            "设备看到的网关地址（公网入口 + /device，经 API 网关）："
            "能力代理的地址 = 它 + /u/{上游编号}。改了以后，会话下一轮登记时换成新地址"
        ),
    )
    min_connector_version: str = param(
        "1.0.0",
        name="connector.min_version",
        pattern=r"^\d+(\.\d+){0,2}$",
        description="连接器的最低版本（如 1.2.0）：低于它的新连接被拒绝、提示升级；已连上的不断",
    )
    presence_ttl_s: int = param(
        90,
        name="presence.ttl_s",
        restart=True,
        ge=3,
        description=(
            "在线表条目多久过期（秒）；心跳每 1/3 续一次。实例崩溃时它的条目最多这么久后消失"
        ),
    )
    binding_ttl_s: int = param(
        7 * 24 * 3600,
        name="session.binding_ttl_s",
        restart=True,
        ge=60,
        description="会话登记多久过期（秒）；每次登记、每次代理调用都续",
    )
    stall_s: float = param(
        30.0,
        name="link.stall_s",
        gt=0,
        description="一路的窗口迟迟不还，超过这么久（秒）就只关这一路。之后连上的设备生效",
    )
    max_message_bytes: int = param(
        32 * 1024 * 1024,
        name="link.max_message_bytes",
        restart=True,
        ge=1024 * 1024,
        description="会话流里单条消息的上限（字节），与 bridge 一致",
    )
    proxy_connect_timeout_s: float = param(
        10.0,
        name="proxy.connect_timeout_s",
        restart=True,
        gt=0,
        description="能力代理连上游的超时（秒）。不设读超时：模型、MCP 调用可能要很久",
    )

    def own_url(self) -> str:
        if self.instance_url:
            return self.instance_url.rstrip("/")
        ip = os.environ.get("POD_IP", "127.0.0.1")
        return f"http://{ip}:{self.http_port}"


@lru_cache
def get_settings() -> GatewaySettings:
    return GatewaySettings()
