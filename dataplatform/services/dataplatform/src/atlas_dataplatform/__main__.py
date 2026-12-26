from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path
from typing import Any

import atlas_appconfig
import atlas_opsapi
from atlas_lifecycle import ServiceSchema
from atlas_servicekit import Service
from atlas_tenancy import tenant_log_fields

from .params import CONFIG_KEYS
from .settings import PlatformSettings, get_settings

SCHEMA = ServiceSchema(
    Path(__file__).resolve().parent / "migrations",
    embedded=(
        atlas_appconfig.SCHEMA,
        atlas_opsapi.SCHEMA,
    ),
)

service = Service(
    "dataplatform",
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


@service.server("worker", help="执行器：领取任务、启动同步 Pod、提交加工 SQL")
def worker() -> Any:
    from .api.worker import create_worker_app

    return create_worker_app()


async def _bootstrap(
    settings: PlatformSettings, root_password: str, nodes: list[str], rotate: bool
) -> None:
    from .warehouse.roles import bootstrap, join_nodes
    from .wiring import DataPlatform

    where = settings.warehouse_host, settings.warehouse_port
    dp = DataPlatform.build(settings)
    try:
        for node in await join_nodes(*where, root_password, nodes):
            print(f"登记了计算节点 {node}")
        if await dp.accounts.saved() and not rotate:
            print("分析库已初始化")
            return
        accounts = await bootstrap(*where, root_password)
        await dp.accounts.save(accounts)
    finally:
        await dp.aclose()
    print(f"分析库初始化完成，{len(accounts)} 个平台账号已加密保存")


async def _list_sources(settings: PlatformSettings) -> None:
    from .wiring import DataPlatform

    dp = DataPlatform.build(settings)
    try:
        rows = await dp.catalog.sources()
    finally:
        await dp.aclose()
    out = [{"code": r.code, "status": r.status, "reason": r.status_reason} for r in rows]
    print(json.dumps(out, ensure_ascii=False))


async def _register(settings: PlatformSettings, items: list[dict[str, object]]) -> None:
    from .catalog import SourceSpec
    from .wiring import DataPlatform

    dp = DataPlatform.build(settings)
    try:
        await dp.catalog.load_repo()
        # 逐个：业务库只有几个，每个先试读再存
        for item in items:
            spec = SourceSpec(**item)  # type: ignore[arg-type]
            await dp.catalog.register_source(spec)
            print(f"已登记 {spec.code}")
    finally:
        await dp.aclose()


def _bootstrap_args(p: argparse.ArgumentParser) -> None:
    p.add_argument("--compute-node", action="append", default=[], metavar="主机名:心跳端口")
    p.add_argument("--rotate", action="store_true", help="已初始化时也重置平台账号密码")


@service.command("bootstrap", help="初始化分析库；root 密码从标准输入读取", args=_bootstrap_args)
def bootstrap_command(args: argparse.Namespace) -> int:
    password = sys.stdin.readline().strip()
    if not password:
        print("✗ root 密码需从标准输入读取，当前为空", file=sys.stderr)
        return 2
    asyncio.run(_bootstrap(get_settings(), password, args.compute_node, args.rotate))
    return 0


@service.command(
    "sources",
    help="业务库；register 的内容从标准输入读取（JSON 数组）",
    args=lambda p: p.add_argument("action", choices=["list", "register"]),
)
def sources_command(args: argparse.Namespace) -> None:
    if args.action == "list":
        asyncio.run(_list_sources(get_settings()))
    else:
        asyncio.run(_register(get_settings(), json.load(sys.stdin)))


if __name__ == "__main__":
    raise SystemExit(service.main())
