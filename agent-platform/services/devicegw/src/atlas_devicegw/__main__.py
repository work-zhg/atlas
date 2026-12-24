"""设备网关的入口。

python -m atlas_devicegw serve      起服务（默认 :8095）
python -m atlas_devicegw migrate    升级自己的库到最新（只有应用配置的表）
python -m atlas_devicegw params | config | openapi    见 atlas_servicekit/service.py
"""

from __future__ import annotations

from typing import Any

import atlas_appconfig
from atlas_lifecycle import ServiceSchema
from atlas_servicekit import Service

from .params import CONFIG_KEYS
from .settings import GatewaySettings, get_settings

#: 设备网关没有自己的表，库里只有应用配置（系统参数）
SCHEMA = ServiceSchema(None, embedded=(atlas_appconfig.SCHEMA,))

service = Service("devicegw", settings=get_settings, schema=SCHEMA, keys=lambda _: CONFIG_KEYS)
migrate = service.migrate


def _websocket(settings: GatewaySettings) -> dict[str, Any]:
    return {
        # 会话流里单条消息最大 32 MB（与 bridge 一致）；uvicorn 默认只收 16 MB
        "ws_max_size": settings.max_message_bytes + 1024,
        # 连接器每 20 秒 ping 一次；这边也 ping，及时发现电脑睡眠、换网络
        "ws_ping_interval": 20.0,
        "ws_ping_timeout": 20.0,
        "proxy_headers": True,
    }


@service.server(options=_websocket)
def serve() -> Any:
    from .api.app import create_app

    return create_app(get_settings())


if __name__ == "__main__":
    raise SystemExit(service.main())
