"""记忆服务的入口与运维命令。

    python -m atlas_memory serve                     起 HTTP 服务（默认 :8060）
    python -m atlas_memory migrate                   升级记忆库到最新（含运营接口、应用配置的表）
    python -m atlas_memory params | config | openapi    见 atlas_servicekit/service.py
    python -m atlas_memory scope list
    python -m atlas_memory scope add <编码> --key uid [--key project] [--description …]
                                     [--check-permission] [--data-code …] [--if-missing] [--actor …]
    python -m atlas_memory scope set <编码> [--description …]
                                     [--check-permission | --no-check-permission]

★ Atlas 需要的作用域（记忆设计 §4.1，本期只用「用户」）。部署时（deploy/services/memory.yaml）
  在迁移之后用 --if-missing 建好它；打开了数据权限开关的作用域，它的数据编码由运营人员在运营中心
  录入（见 README「用户中心登记」）：
    python -m atlas_memory scope add user --key uid --description 用户 \
        --check-permission --if-missing
"""

from __future__ import annotations

import argparse
import asyncio
import getpass
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

import atlas_appconfig
import atlas_opsapi
from atlas_lifecycle import ServiceSchema
from atlas_servicekit import Service
from atlas_tenancy import tenant_log_fields

from .db.session import get_engine, get_sessionmaker
from .instance.registry import InstanceRegistry, scope_view
from .params import CONFIG_KEYS
from .settings import get_settings

SCHEMA = ServiceSchema(
    Path(__file__).resolve().parent / "migrations",
    embedded=(atlas_appconfig.SCHEMA, atlas_opsapi.SCHEMA),
)

service = Service(
    "memory",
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


def _scope_args(parser: argparse.ArgumentParser) -> None:
    scope = parser.add_subparsers(dest="action", required=True)
    scope.add_parser("list")
    add = scope.add_parser("add")
    add.add_argument("code")
    add.add_argument("--key", action="append", required=True, help="关联主键字段，可重复，有序")
    add.add_argument("--description")
    add.add_argument("--check-permission", action="store_true")
    add.add_argument("--data-code")
    add.add_argument("--if-missing", action="store_true", help="已存在就什么也不做（部署用）")
    add.add_argument("--actor", help="操作人（默认当前系统用户）")
    upd = scope.add_parser("set")
    upd.add_argument("code")
    upd.add_argument("--description")
    upd.add_argument("--check-permission", action=argparse.BooleanOptionalAction, default=None)
    upd.add_argument("--data-code")


async def _with_scopes(fn: Callable[[InstanceRegistry], Awaitable[Any]]) -> Any:
    try:
        async with get_sessionmaker()() as session:
            result = await fn(InstanceRegistry(session))
            await session.commit()
            return result
    finally:
        await get_engine().dispose()


def _print_scope(view: dict[str, Any]) -> None:
    check = f"数据权限 {view['data_code']}" if view["check_permission"] else "不校验数据权限"
    print(
        f"{view['code']:<16} 字段={','.join(view['key_fields']):<16} {check}  {view['description']}"
    )


@service.command("scope", help="作用域", args=_scope_args)
def scope_command(args: argparse.Namespace) -> int:
    if args.action == "list":
        rows = asyncio.run(_with_scopes(lambda svc: _views(svc)))
        for view in rows:
            _print_scope(view)
        return 0
    if args.action == "add":

        async def _add(svc: InstanceRegistry) -> dict[str, Any] | None:
            if args.if_missing and await svc.find_scope(args.code) is not None:
                return None  # 已有就不动：作用域归管理员管，部署脚本不覆盖它的设置
            row = await svc.define_scope(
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

        async def _set(svc: InstanceRegistry) -> dict[str, Any]:
            row = await svc.update_scope(
                args.code,
                description=args.description,
                check_permission=args.check_permission,
                data_code=args.data_code,
            )
            return scope_view(row)

        _print_scope(asyncio.run(_with_scopes(_set)))
        return 0
    raise AssertionError(args.action)


async def _views(svc: InstanceRegistry) -> list[dict[str, Any]]:
    return [scope_view(s) for s in await svc.scopes()]


if __name__ == "__main__":
    raise SystemExit(service.main())
