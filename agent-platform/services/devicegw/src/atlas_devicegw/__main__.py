"""设备网关的入口。

python -m atlas_devicegw serve      起服务（默认 :8095）
python -m atlas_devicegw migrate    升级自己的库到最新（只有应用配置的表）
python -m atlas_devicegw params list | params seed 文件.json
                                    系统参数：列出声明；部署时写初始值（只写还没覆盖的）
"""

from __future__ import annotations

import argparse
import asyncio
import logging


def serve() -> None:
    import uvicorn
    from atlas_appconfig import preload

    from .app import create_app
    from .settings import get_settings

    settings = get_settings()
    # 系统参数先读一次库里的值：单条消息上限这类启动时就用掉的，要在建服务之前拿到
    preload(settings, settings.database_url)
    uvicorn.run(
        create_app(settings),
        host="0.0.0.0",
        port=settings.http_port,
        # 会话流里单条消息最大 32 MB（与 bridge 一致）；uvicorn 默认只收 16 MB
        ws_max_size=settings.max_message_bytes + 1024,
        # 连接器每 20 秒 ping 一次；这边也 ping，及时发现电脑睡眠、换网络
        ws_ping_interval=20.0,
        ws_ping_timeout=20.0,
        proxy_headers=True,
    )


def migrate() -> None:
    """建 / 升级应用配置的表（库自带迁移，版本表单独一张）。"""
    from atlas_appconfig import upgrade
    from sqlalchemy.ext.asyncio import create_async_engine
    from sqlalchemy.pool import NullPool

    from .settings import get_settings

    async def run() -> None:
        engine = create_async_engine(get_settings().database_url, poolclass=NullPool)
        try:
            async with engine.begin() as conn:
                await conn.run_sync(upgrade)
        finally:
            await engine.dispose()

    asyncio.run(run())


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    parser = argparse.ArgumentParser(prog="python -m atlas_devicegw")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("serve")
    sub.add_parser("migrate")
    pr = sub.add_parser("params", help="系统参数：list 列出声明；seed 写部署时的初始值")
    pr.add_argument("action", choices=["list", "seed"])
    pr.add_argument("file", nargs="?", help="seed 的初始值文件（JSON {key: 值}；- 表示标准输入）")
    args = parser.parse_args(argv)
    if args.command == "serve":
        serve()
        return 0
    if args.command == "migrate":
        migrate()
        return 0
    if args.command == "params":
        from atlas_appconfig import params_command

        from .params import CONFIG_KEYS
        from .settings import GatewaySettings, get_settings

        return params_command(
            args.action,
            settings_cls=GatewaySettings,
            database_url=get_settings().database_url,
            keys=CONFIG_KEYS,
            file=args.file,
        )
    raise AssertionError(args.command)


if __name__ == "__main__":
    raise SystemExit(main())
