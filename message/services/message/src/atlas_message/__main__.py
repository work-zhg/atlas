"""消息服务的入口与运维命令（kubectl exec 进 Pod 里跑）。

python -m atlas_message serve       接口进程：消息、机器人、账号接口（默认 :8170）
python -m atlas_message connector   连接进程：守长连接，处理收到的，投递，发送；端口只给探针
python -m atlas_message migrate     升级库（本服务的表，再加运营接口库、应用配置库的迁移）
python -m atlas_message params | config | openapi    见 atlas_servicekit/service.py
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import atlas_appconfig
import atlas_opsapi
from atlas_lifecycle import ServiceSchema
from atlas_servicekit import Service
from atlas_tenancy import tenant_log_fields

from .params import CONFIG_KEYS
from .settings import get_settings

SCHEMA = ServiceSchema(
    Path(__file__).resolve().parent / "migrations",
    embedded=(atlas_appconfig.SCHEMA, atlas_opsapi.SCHEMA),
)

service = Service(
    "message",
    settings=get_settings,
    schema=SCHEMA,
    keys=lambda _: CONFIG_KEYS,
    log_fields=tenant_log_fields,
)
migrate = service.migrate


@service.server()
def serve() -> Any:
    from .api.app import create_app

    return create_app()


@service.server("connector", help="连接进程：守长连接，处理收到的，投递，发送")
def connector() -> Any:
    from .api.connector import create_connector_app

    return create_connector_app()


if __name__ == "__main__":
    raise SystemExit(service.main())
