"""报表平台的入口与运维命令（kubectl exec 进 Pod 里跑）。

python -m atlas_report serve       起 HTTP 服务（默认 :8130）
python -m atlas_report migrate     升级元数据库（本服务的表，再加运营接口库、应用配置库的迁移）
python -m atlas_report presets --prometheus http://主机:9090
                                   把系统预置的看板（主机与容器）装进平台企业；可以重复跑
python -m atlas_report params | config | openapi    见 atlas_servicekit/service.py
"""

from __future__ import annotations

import argparse
import asyncio
import logging
from pathlib import Path
from typing import Any

import atlas_appconfig
import atlas_opsapi
from atlas_lifecycle import ServiceSchema
from atlas_servicekit import Service
from atlas_tenancy import TenantScope, tenant_log_fields

from .params import CONFIG_KEYS
from .settings import get_settings

logger = logging.getLogger(__name__)

SCHEMA = ServiceSchema(
    Path(__file__).resolve().parent / "migrations",
    embedded=(atlas_appconfig.SCHEMA, atlas_opsapi.SCHEMA),
)

service = Service(
    "report",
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


def _presets_args(p: argparse.ArgumentParser) -> None:
    p.add_argument("--prometheus", required=True, help="平台指标库的地址，如 http://主机:9090")


@service.command("presets", help="把系统预置的看板装进平台企业", args=_presets_args)
def presets(args: argparse.Namespace) -> int:
    from .db.session import get_engine
    from .presets import BOARDS
    from .wiring import Report

    async def run() -> int:
        rp = Report.build(get_settings())
        try:
            tenant = await rp.uc.system_tenant()
            if tenant is None:
                logger.warning(
                    "还没给平台企业开通报表平台，预置看板没有装：在运营中心开通以后再跑一次"
                )
                return 0
            TenantScope.bind(tenant)
            async with rp.sessions() as session:
                changed = await rp.presets(session, tenant).install(args.prometheus, BOARDS)
                await session.commit()
            logger.info("预置看板装好了，改动：%s", "、".join(changed) or "没有")
            return 0
        finally:
            await rp.aclose()
            await get_engine().dispose()

    return asyncio.run(run())


if __name__ == "__main__":
    raise SystemExit(service.main())
