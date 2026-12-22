"""AI TeamFlow 的入口与运维命令。

python -m atlas_teamflow serve      起 HTTP 服务（默认 :8040；内嵌投递器和通知器）
python -m atlas_teamflow migrate    升级 TeamFlow 库（本服务的表 + 运营接口库、应用配置的表）
python -m atlas_teamflow params list | params seed 文件.json
                                    系统参数：列出声明；部署时写初始值（只写还没覆盖的）
"""

from __future__ import annotations

import argparse
import logging
import os
import sys
from pathlib import Path

import atlas_appconfig
import atlas_opsapi
from atlas_lifecycle import ServiceSchema
from atlas_lifecycle import serve as run_server

from .errors import TFError
from .settings import get_settings

SCHEMA = ServiceSchema(
    Path(__file__).resolve().parent / "migrations",
    embedded=(atlas_appconfig.SCHEMA, atlas_opsapi.SCHEMA),
)


def _port() -> int:
    """★ 不用 ATLAS_TF_PORT 一类名字：k8s Service 会注入同名遗留变量。"""
    raw = os.environ.get("ATLAS_TF_HTTP_PORT", "").strip()
    return int(raw) if raw.isdigit() else 8040


def serve() -> None:
    from .api.app import create_app

    SCHEMA.require_current(get_settings().database_url)
    run_server(create_app(), host=os.environ.get("ATLAS_TF_HOST", "0.0.0.0"), port=_port())


def migrate(revision: str = "head") -> None:
    """本服务的表，和嵌在同一个库里的公共库的表（运营接口、应用配置）。"""
    SCHEMA.migrate(get_settings().database_url, revision)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m atlas_teamflow")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("serve")
    sub.add_parser("migrate")
    pr = sub.add_parser("params", help="系统参数：list 列出声明；seed 写部署时的初始值")
    pr.add_argument("action", choices=["list", "seed"])
    pr.add_argument("file", nargs="?", help="seed 的初始值文件（JSON {key: 值}；- 表示标准输入）")
    return parser


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    args = _parser().parse_args(argv)
    if args.command == "params":
        from atlas_appconfig import params_command

        from .params import CONFIG_KEYS
        from .settings import TFSettings

        return params_command(
            args.action,
            settings_cls=TFSettings,
            database_url=get_settings().database_url,
            keys=CONFIG_KEYS,
            file=args.file,
        )
    if args.command == "serve":
        # create_app 里就建好的客户端、后台任务要用库里的系统参数：先读一次
        from atlas_appconfig import preload

        preload(get_settings(), get_settings().database_url)
    try:
        if args.command == "serve":
            serve()
            return 0
        if args.command == "migrate":
            migrate()
            return 0
    except TFError as exc:
        print(f"✗ {exc.message}", file=sys.stderr)
        return 1
    raise AssertionError(args.command)


if __name__ == "__main__":
    raise SystemExit(main())
