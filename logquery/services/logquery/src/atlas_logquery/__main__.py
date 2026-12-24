"""日志查询的入口与运维命令（kubectl exec 进 Pod 里跑）。

python -m atlas_logquery serve       查日志、运营接口（默认 :8160）
python -m atlas_logquery migrate     升级日志查询库（本服务的表，和运营接口库、应用配置库的表）
python -m atlas_logquery params | config | openapi    见 atlas_servicekit/service.py
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import atlas_appconfig
import atlas_opsapi
from atlas_lifecycle import ServiceSchema
from atlas_servicekit import Service

from .params import CONFIG_KEYS
from .settings import get_settings

SCHEMA = ServiceSchema(
    Path(__file__).resolve().parent / "migrations",
    embedded=(atlas_appconfig.SCHEMA, atlas_opsapi.SCHEMA),
)

service = Service("logquery", settings=get_settings, schema=SCHEMA, keys=lambda _: CONFIG_KEYS)
migrate = service.migrate


@service.server()
def serve() -> Any:
    from .api.app import create_app

    return create_app()


if __name__ == "__main__":
    raise SystemExit(service.main())
