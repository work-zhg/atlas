from __future__ import annotations

from typing import Any

import atlas_appconfig
from atlas_lifecycle import ServiceSchema
from atlas_servicekit import Service

from .params import CONFIG_KEYS
from .settings import GatewaySettings, get_settings

SCHEMA = ServiceSchema(None, embedded=(atlas_appconfig.SCHEMA,))

service = Service("devicegw", settings=get_settings, schema=SCHEMA, keys=lambda _: CONFIG_KEYS)
migrate = service.migrate


def _websocket(settings: GatewaySettings) -> dict[str, Any]:
    return {
        "ws_max_size": settings.max_message_bytes + 1024,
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
