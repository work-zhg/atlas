from __future__ import annotations

import argparse
import asyncio
from pathlib import Path
from typing import Any

import atlas_appconfig
from atlas_lifecycle import ServiceSchema
from atlas_servicekit import Service

from .params import CONFIG_KEYS
from .settings import get_settings

SCHEMA = ServiceSchema(
    Path(__file__).resolve().parent / "migrations",
    embedded=(atlas_appconfig.SCHEMA,),
)

service = Service(
    "opscenter",
    settings=get_settings,
    schema=SCHEMA,
    keys=lambda _: CONFIG_KEYS,
)
migrate = service.migrate


@service.server()
def serve() -> Any:
    from .api.app import create_app

    return create_app()


@service.command("sync-catalog", help="把自己的应用目录同步进用户中心、给系统租户开通")
def sync_catalog(_: argparse.Namespace) -> None:
    from .access import CatalogSync, ModuleCatalog
    from .gateway import OpsClient
    from .systems import system_registry

    settings = get_settings()
    registry = system_registry(settings)

    async def _go() -> None:
        client = OpsClient(registry, settings)
        try:
            await CatalogSync(client, ModuleCatalog(registry), settings.home_url).run()
        finally:
            await client.aclose()

    asyncio.run(_go())
    print("已同步运营中心的应用目录，并给系统租户开通")


if __name__ == "__main__":
    raise SystemExit(service.main())
