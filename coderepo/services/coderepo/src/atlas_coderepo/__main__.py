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
