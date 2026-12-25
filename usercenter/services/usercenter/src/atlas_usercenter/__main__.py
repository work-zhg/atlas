"""用户中心的入口与运维命令。

python -m atlas_usercenter serve        起 HTTP 服务（默认 :8030）
python -m atlas_usercenter migrate      升级用户中心库（含应用配置的表）并同步内置应用
python -m atlas_usercenter params | config | openapi    见 atlas_servicekit/service.py
python -m atlas_usercenter bootstrap --company 星海科技 --account admin --name 管理员 --email …
                                        首次部署：建根部门与首个超级管理员（临时密码只输出这一次）
python -m atlas_usercenter bootstrap-system --code platform --company 平台运营 \
        --account admin --name … --email …
                                        建系统租户（运营团队，只能有一个；运营中心只能开给它）
python -m atlas_usercenter move-system --to default
                                        把系统租户换成已有的企业（原来的变成普通企业）
python -m atlas_usercenter jwt-keygen   生成一把访问令牌的签名私钥
                                        （放进部署 Secret：ATLAS_UC_JWT_SIGNING_KEY）
"""

from __future__ import annotations

import argparse
import asyncio
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import TYPE_CHECKING, Any

import atlas_appconfig
from atlas_lifecycle import ServiceSchema
from atlas_servicekit import Service, make_sessions, transaction
from sqlalchemy.ext.asyncio import AsyncEngine

from .db.session import get_engine, get_sessionmaker
from .params import CONFIG_KEYS
from .settings import get_settings

if TYPE_CHECKING:
    from .provisioning.service import Opened, TenantProvisioning
    from .provisioning.spec import AdminSpec

SCHEMA = ServiceSchema(
    Path(__file__).resolve().parent / "migrations",
    embedded=(atlas_appconfig.SCHEMA,),
)


async def _sync_builtin(engine: AsyncEngine) -> None:
    """升级完库，把代码里定的内置应用同步进去。"""
    from .catalog.sync import sync_builtin

    async with transaction(make_sessions(engine)) as session:
        await sync_builtin(session)


service = Service(
    "usercenter",
    settings=get_settings,
    schema=SCHEMA,
    keys=lambda _: CONFIG_KEYS,
    after_migrate=_sync_builtin,
)
migrate = service.migrate


@service.server()
def serve() -> Any:
    from .api.app import create_app

    return create_app(cors_origins=get_settings().cors_origins)


def _person_args(p: argparse.ArgumentParser) -> None:
    p.add_argument("--account", required=True)
    p.add_argument("--name", required=True)
    p.add_argument("--email", required=True)


def _bootstrap_args(p: argparse.ArgumentParser) -> None:
    p.add_argument("--company", required=True, help="根部门（公司）名称")
    _person_args(p)


def _bootstrap_system_args(p: argparse.ArgumentParser) -> None:
    p.add_argument("--code", required=True, help="企业代码（登录运营中心时填）")
    p.add_argument("--company", required=True, help="租户名称，如 平台运营")
    _person_args(p)


def _move_system_args(p: argparse.ArgumentParser) -> None:
    p.add_argument("--to", required=True, help="已有企业的企业代码")


def _provision[T](run: Callable[[TenantProvisioning], Awaitable[T]]) -> T:
    """在一个事务里做完；run 返回要打印的内容，在事务里就取好。"""
    from .kernel.audit import Actor
    from .provisioning.service import TenantProvisioning

    async def _go() -> T:
        try:
            async with get_sessionmaker()() as session:
                result = await run(TenantProvisioning(session, Actor.system(), get_settings()))
                await session.commit()
                return result
        finally:
            await get_engine().dispose()

    return asyncio.run(_go())


def _open(run: Callable[[TenantProvisioning], Awaitable[Opened]]) -> tuple[str, str | None]:
    """建租户 → (首个超级管理员的账号, 临时密码)。"""

    async def _go(p: TenantProvisioning) -> tuple[str, str | None]:
        opened = await run(p)
        return opened.admin.account, opened.temp_password

    return _provision(_go)


def _admin(args: argparse.Namespace) -> AdminSpec:
    from .provisioning.spec import AdminSpec

    return AdminSpec(account=args.account, name=args.name, email=args.email)


@service.command("bootstrap", help="首次部署：建根部门与首个超级管理员", args=_bootstrap_args)
def bootstrap(args: argparse.Namespace) -> int:
    account, temp = _open(lambda p: p.open_first(args.company, _admin(args)))
    print(f"已创建根部门「{args.company}」与超级管理员 {account}")
    print(f"临时密码（只显示这一次，首次登录须修改）：{temp}")
    return 0


@service.command(
    "bootstrap-system", help="建系统租户（运营团队，只能有一个）", args=_bootstrap_system_args
)
def bootstrap_system(args: argparse.Namespace) -> int:
    account, temp = _open(lambda p: p.open_system(args.code, args.company, _admin(args)))
    print(f"已创建系统租户 {args.code}「{args.company}」与超级管理员 {account}")
    print(f"临时密码（只显示这一次，首次登录须修改）：{temp}")
    print("下一步：运营中心启动后会给系统租户开通自己；在用户中心里给运营人员授运营模块")
    return 0


@service.command("move-system", help="把系统租户换成已有的企业", args=_move_system_args)
def move_system(args: argparse.Namespace) -> int:
    async def _go(p: TenantProvisioning) -> list[str]:
        moved = await p.move_system(args.to)
        now = f"{moved.tenant.code}「{moved.tenant.name}」"
        if moved.previous is None and not moved.apps:
            return [f"系统租户是 {now}"]
        apps = "、".join(a.name for a in moved.apps) or "没有要搬的应用"
        old = moved.previous
        return [
            f"系统租户换成了 {now}；跟着开通：{apps}",
            *([] if old is None else [f"原来的 {old.code}「{old.name}」现在是普通企业"]),
            "下一步：在用户中心里给新的运营人员授运营模块（原来的授权不会跟过来）",
        ]

    print("\n".join(_provision(_go)))
    return 0


@service.command("jwt-keygen", help="生成一把访问令牌的签名私钥", params=False)
def jwt_keygen(_: argparse.Namespace) -> int:
    from .auth.tokens import new_signing_key

    kid, private, public = new_signing_key()
    print(f"# kid：{kid}")
    print("# 私钥 → 部署 Secret 的 ATLAS_UC_JWT_SIGNING_KEY（只在用户中心里）：")
    print(private, end="")
    print("# 公钥 → 换钥时先放进旧实例的 ATLAS_UC_JWT_PUBLISHED_KEYS：")
    print(public, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(service.main())
