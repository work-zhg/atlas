"""运营中心的入口与运维命令。

python -m atlas_opscenter serve                 起 HTTP 服务（默认 :8100）
python -m atlas_opscenter migrate               升级运营库（含应用配置的表）
python -m atlas_opscenter sync-catalog          把自己的应用目录同步进用户中心、给系统租户开通
                                                （服务里也定时做）
python -m atlas_opscenter params list | params seed 文件.json
                                                系统参数：列出声明；部署时写初始值（只写还没设过的）

★ 运营人员不在这里建：先在用户中心建系统租户（python -m atlas_usercenter bootstrap-system），
  系统租户的管理员在用户中心里开账号、授运营模块。
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import os
import sys
from pathlib import Path

from .errors import OpsError
from .settings import get_settings

MIGRATIONS_DIR = Path(__file__).resolve().parent / "migrations"


def _preload() -> None:
    """系统参数先读一次库里的值：各系统的地址、超时这类建对象时就用掉的，要在那之前拿到。
    ★ 命令行也要（sync-catalog 要知道用户中心在哪），不然用的是代码里的本机默认。"""
    from atlas_appconfig import preload

    settings = get_settings()
    preload(settings, settings.database_url)


def serve() -> None:
    import uvicorn

    from .api.app import create_app

    _preload()
    port = get_settings().http_port
    uvicorn.run(create_app(), host=os.environ.get("ATLAS_OPS_HOST", "0.0.0.0"), port=port)


def migrate(revision: str = "head") -> None:
    from alembic import command
    from alembic.config import Config

    cfg = Config()
    cfg.set_main_option("script_location", str(MIGRATIONS_DIR))
    cfg.set_main_option("sqlalchemy.url", get_settings().database_url)
    command.upgrade(cfg, revision)
    asyncio.run(_upgrade_appconfig())


async def _upgrade_appconfig() -> None:
    """系统参数的表（库自带迁移，版本表单独一张）。"""
    from atlas_appconfig import upgrade
    from sqlalchemy.ext.asyncio import create_async_engine
    from sqlalchemy.pool import NullPool

    engine = create_async_engine(get_settings().database_url, poolclass=NullPool)
    try:
        async with engine.begin() as conn:
            await conn.run_sync(upgrade)
    finally:
        await engine.dispose()


def sync_catalog() -> int:
    """手动同步一次自己的应用目录（运营服务启动后也会定时做）：部署后想马上登录时用。"""
    from .access import CatalogSync, ModuleCatalog
    from .gateway import OpsClient
    from .systems import system_registry

    _preload()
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
    return 0


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m atlas_opscenter")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("serve")
    sub.add_parser("migrate")
    sub.add_parser("sync-catalog")
    pr = sub.add_parser("params", help="系统参数：list 列出声明；seed 写部署时的初始值")
    pr.add_argument("action", choices=["list", "seed"])
    pr.add_argument("file", nargs="?", help="seed 的初始值文件（JSON {key: 值}；- 表示标准输入）")
    return parser


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    args = _parser().parse_args(argv)
    try:
        if args.command == "serve":
            serve()
            return 0
        if args.command == "migrate":
            migrate()
            return 0
        if args.command == "sync-catalog":
            return sync_catalog()
        if args.command == "params":
            from atlas_appconfig import params_command

            from .params import CONFIG_KEYS
            from .settings import OpsSettings

            return params_command(
                args.action,
                settings_cls=OpsSettings,
                database_url=get_settings().database_url,
                keys=CONFIG_KEYS,
                file=args.file,
            )
    except OpsError as exc:
        print(f"✗ {exc.message}", file=sys.stderr)
        return 1
    raise AssertionError(args.command)


if __name__ == "__main__":
    raise SystemExit(main())
