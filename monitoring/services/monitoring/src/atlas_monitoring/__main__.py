"""监控告警平台的入口与运维命令（kubectl exec 进 Pod 里跑）。

python -m atlas_monitoring serve       查数、下发规则、收告警、发通知、运营接口（默认 :8150）
python -m atlas_monitoring migrate     升级监控告警库（本服务的表，和运营接口库、应用配置库的表）
python -m atlas_monitoring rules       打印现在该下发的业务规则文件，不写到哪里去
python -m atlas_monitoring params | config | openapi    见 atlas_servicekit/service.py
"""

from __future__ import annotations

import argparse
import asyncio
from pathlib import Path
from typing import Any

import atlas_appconfig
import atlas_opsapi
from atlas_lifecycle import ServiceSchema
from atlas_servicekit import Service

from .params import CONFIG_KEYS
from .settings import MonitoringSettings, get_settings

SCHEMA = ServiceSchema(
    Path(__file__).resolve().parent / "migrations",
    embedded=(atlas_appconfig.SCHEMA, atlas_opsapi.SCHEMA),
)

service = Service("monitoring", settings=get_settings, schema=SCHEMA, keys=lambda _: CONFIG_KEYS)
migrate = service.migrate


@service.server()
def serve() -> Any:
    from .api.app import create_app

    return create_app()


async def _print_rules(settings: MonitoringSettings) -> None:
    from .release import render
    from .wiring import Monitoring

    app = Monitoring.build(settings)
    try:
        print(render(await app.configs.live()).text, end="")
    finally:
        await app.aclose()


@service.command("rules", help="打印现在该下发的业务规则文件")
def rules_command(args: argparse.Namespace) -> None:
    asyncio.run(_print_rules(get_settings()))


if __name__ == "__main__":
    raise SystemExit(service.main())
