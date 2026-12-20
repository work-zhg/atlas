"""记忆服务的入口与运维命令。

    python -m atlas_memory serve                     起 HTTP 服务（默认 :8060）
    python -m atlas_memory migrate                   升级记忆库到最新（含运营接口、应用配置的表）
    python -m atlas_memory params list | params seed 文件.json
                                     系统参数：列出声明；部署时写初始值（只写还没覆盖的）
    python -m atlas_memory scope list
    python -m atlas_memory scope add <编码> --key uid [--key project] [--description …]
                                     [--check-permission] [--data-code …] [--if-missing]
    python -m atlas_memory scope set <编码> [--description …]
                                     [--check-permission | --no-check-permission]

★ Atlas 需要的作用域（记忆设计 §4.1，本期只用「用户」）。部署清单（deploy/local/36-memory.yaml）
  在迁移之后用 --if-missing 建好它；打开了数据权限开关的作用域，它的数据编码由运营人员在运营中心
  录入（见 README「用户中心登记」）：
    python -m atlas_memory scope add user --key uid --description 用户 \
        --check-permission --if-missing
"""

from __future__ import annotations

import argparse
import asyncio
import getpass
import logging
import os
import sys
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

from .db.session import get_engine, get_sessionmaker
from .errors import MemoryServiceError
from .scopes import ScopeService, scope_view
from .settings import get_settings

MIGRATIONS_DIR = Path(__file__).resolve().parent / "migrations"


def _port() -> int:
    """★ 不用 ATLAS_MEMORY_PORT：Service 名叫 atlas-memory 时 kubelet 会注入
    ATLAS_MEMORY_PORT=tcp://… 这种遗留变量（atlas-config 踩过同一个坑）。"""
    raw = os.environ.get("ATLAS_MEMORY_HTTP_PORT", "").strip()
    return int(raw) if raw.isdigit() else 8060


def serve() -> None:
    import uvicorn

    from .api.app import create_app

    uvicorn.run(create_app(), host=os.environ.get("ATLAS_MEMORY_HOST", "0.0.0.0"), port=_port())


def migrate(revision: str = "head") -> None:
    """本服务的表，再加运营接口库的两张表（租户状态、运营请求；各自的版本表）。"""
    from alembic import command
    from alembic.config import Config

    cfg = Config()
    cfg.set_main_option("script_location", str(MIGRATIONS_DIR))
    cfg.set_main_option("sqlalchemy.url", get_settings().database_url)
    command.upgrade(cfg, revision)
    asyncio.run(_upgrade_opsapi())


async def _upgrade_opsapi() -> None:
    """嵌入的公共库的表：运营接口库、应用配置（系统参数）；各自的版本表。"""
    from atlas_appconfig import upgrade as upgrade_appconfig
    from atlas_opsapi import upgrade
    from sqlalchemy.ext.asyncio import create_async_engine
    from sqlalchemy.pool import NullPool

    engine = create_async_engine(get_settings().database_url, poolclass=NullPool)
    try:
        async with engine.begin() as conn:
            await conn.run_sync(upgrade)
            await conn.run_sync(upgrade_appconfig)
    finally:
        await engine.dispose()


async def _with_scopes(fn: Callable[[ScopeService], Awaitable[Any]]) -> Any:
    try:
        async with get_sessionmaker()() as session:
            result = await fn(ScopeService(session))
            await session.commit()
            return result
    finally:
        await get_engine().dispose()


def _print_scope(view: dict[str, Any]) -> None:
    check = f"数据权限 {view['data_code']}" if view["check_permission"] else "不校验数据权限"
    print(
        f"{view['code']:<16} 字段={','.join(view['key_fields']):<16} {check}  {view['description']}"
    )


def scope_command(args: argparse.Namespace) -> int:
    if args.action == "list":
        rows = asyncio.run(_with_scopes(lambda svc: _views(svc)))
        for view in rows:
            _print_scope(view)
        return 0
    if args.action == "add":

        async def _add(svc: ScopeService) -> dict[str, Any] | None:
            if args.if_missing and await svc.find(args.code) is not None:
                return None  # 已有就不动：作用域归管理员管，部署脚本不覆盖它的设置
            row = await svc.create(
                code=args.code,
                description=args.description or "",
                key_fields=args.key,
                check_permission=args.check_permission,
                data_code=args.data_code,
                actor=args.actor or getpass.getuser(),
            )
            return scope_view(row)

        view = asyncio.run(_with_scopes(_add))
        if view is None:
            print(f"作用域 {args.code} 已存在，未改动")
            return 0
        _print_scope(view)
        if view["check_permission"]:
            print(
                f"  打开了数据权限开关：数据编码 {view['data_code']} "
                "要在运营中心录入到应用 memory 名下"
            )
        return 0
    if args.action == "set":

        async def _set(svc: ScopeService) -> dict[str, Any]:
            row = await svc.update(
                args.code,
                description=args.description,
                check_permission=args.check_permission,
                data_code=args.data_code,
            )
            return scope_view(row)

        _print_scope(asyncio.run(_with_scopes(_set)))
        return 0
    raise AssertionError(args.action)


async def _views(svc: ScopeService) -> list[dict[str, Any]]:
    return [scope_view(s) for s in await svc.list()]


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m atlas_memory")
    parser.add_argument("--actor", help="操作人（默认当前系统用户）")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("serve")
    sub.add_parser("migrate")
    pr = sub.add_parser("params", help="系统参数：list 列出声明；seed 写部署时的初始值")
    pr.add_argument("action", choices=["list", "seed"])
    pr.add_argument("file", nargs="?", help="seed 的初始值文件（JSON {key: 值}；- 表示标准输入）")

    scope = sub.add_parser("scope").add_subparsers(dest="action", required=True)
    scope.add_parser("list")
    add = scope.add_parser("add")
    add.add_argument("code")
    add.add_argument("--key", action="append", required=True, help="关联主键字段，可重复，有序")
    add.add_argument("--description")
    add.add_argument("--check-permission", action="store_true")
    add.add_argument("--data-code")
    add.add_argument("--if-missing", action="store_true", help="已存在就什么也不做（部署用）")
    upd = scope.add_parser("set")
    upd.add_argument("code")
    upd.add_argument("--description")
    upd.add_argument("--check-permission", action=argparse.BooleanOptionalAction, default=None)
    upd.add_argument("--data-code")
    return parser


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    args = _parser().parse_args(argv)
    if args.command == "params":
        from atlas_appconfig import params_command

        from .params import CONFIG_KEYS
        from .settings import MemorySettings

        return params_command(
            args.action,
            settings_cls=MemorySettings,
            database_url=get_settings().database_url,
            keys=CONFIG_KEYS,
            file=args.file,
        )
    if args.command == "serve":
        # 系统参数（用户中心的地址……）先读一次库里的值
        from atlas_appconfig import preload

        preload(get_settings(), get_settings().database_url)
    try:
        if args.command == "serve":
            serve()
            return 0
        if args.command == "migrate":
            migrate()
            return 0
        if args.command == "scope":
            return scope_command(args)
    except MemoryServiceError as exc:
        print(f"✗ {exc.message}", file=sys.stderr)
        return 1
    raise AssertionError(args.command)


if __name__ == "__main__":
    raise SystemExit(main())
