"""运营中心的入口与运维命令。

python -m atlas_opscenter serve                 起 HTTP 服务（默认 :8100）
python -m atlas_opscenter migrate               升级运营库（含应用配置的表）
python -m atlas_opscenter sync-catalog          把自己的应用目录同步进用户中心、给系统租户开通
                                                （服务里也定时做）
python -m atlas_opscenter params | config | openapi    见 atlas_servicekit/service.py

★ 运营人员不在这里建：先在用户中心建系统租户（python -m atlas_usercenter bootstrap-system），
  系统租户的管理员在用户中心里开账号、授运营模块。
"""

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
    """运营服务启动后也会定时做：部署后想马上登录时用。"""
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
