"""代码仓库的入口与运维命令（kubectl exec 进 Pod 里跑）。

python -m atlas_coderepo serve       起 HTTP 服务（默认 :8120）
python -m atlas_coderepo migrate     升级代码仓库库（本服务的两张表，再加运营接口库、应用配置）
python -m atlas_coderepo params | config | openapi    见 atlas_servicekit/service.py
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
    embedded=(
        atlas_appconfig.SCHEMA,
        atlas_opsapi.SCHEMA,
    ),
)

service = Service(
    "coderepo",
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


if __name__ == "__main__":
    raise SystemExit(service.main())
