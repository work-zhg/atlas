"""代码仓库的入口与运维命令（kubectl exec 进 Pod 里跑）。

python -m atlas_coderepo serve       起 HTTP 服务（默认 :8120）
python -m atlas_coderepo migrate     升级代码仓库库（本服务的两张表，再加运营接口库、应用配置）
python -m atlas_coderepo params list | params seed 文件.json
                                     系统参数：列出声明；部署时写初始值（只写还没覆盖的）
"""

from __future__ import annotations

import argparse
import logging
import os
from pathlib import Path

import atlas_appconfig
import atlas_opsapi
from atlas_lifecycle import ServiceSchema
from atlas_lifecycle import serve as run_server

from .settings import get_settings

SCHEMA = ServiceSchema(
    Path(__file__).resolve().parent / "migrations",
    embedded=(atlas_appconfig.SCHEMA, atlas_opsapi.SCHEMA),
)


def _port() -> int:
    """★ 不用 ATLAS_CODEREPO_PORT：Service 名 atlas-coderepo 会让 kubelet 注入同名遗留变量。"""
    raw = os.environ.get("ATLAS_CODEREPO_HTTP_PORT", "").strip()
    return int(raw) if raw.isdigit() else 8120


def serve() -> None:
    from .api.app import create_app

    SCHEMA.require_current(get_settings().database_url)
    run_server(create_app(), host=os.environ.get("ATLAS_CODEREPO_HOST", "0.0.0.0"), port=_port())


def migrate(revision: str = "head") -> None:
    """本服务的表，和嵌在同一个库里的公共库的表（运营接口、应用配置）。"""
    SCHEMA.migrate(get_settings().database_url, revision)


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    parser = argparse.ArgumentParser(prog="python -m atlas_coderepo")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("serve")
    sub.add_parser("migrate")
    pr = sub.add_parser("params", help="系统参数：list 列出声明；seed 写部署时的初始值")
    pr.add_argument("action", choices=["list", "seed"])
    pr.add_argument("file", nargs="?", help="seed 的初始值文件（JSON {key: 值}；- 表示标准输入）")
    args = parser.parse_args(argv)
    if args.command == "params":
        from atlas_appconfig import params_command

        from .params import CONFIG_KEYS
        from .settings import CodeRepoSettings

        return params_command(
            args.action,
            settings_cls=CodeRepoSettings,
            database_url=get_settings().database_url,
            keys=CONFIG_KEYS,
            file=args.file,
        )
    if args.command == "serve":
        # create_app 里就建好的客户端要用库里的系统参数：先读一次
        from atlas_appconfig import preload

        preload(get_settings(), get_settings().database_url)
        serve()
    else:
        migrate()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
