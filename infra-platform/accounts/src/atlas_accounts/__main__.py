"""账号管理的命令行。部署时由 K8s 任务跑（deploy/services/accounts.yaml）。

python -m atlas_accounts apply              照清单建库、建账号、授权，口令写进 Secret；可以重复跑
python -m atlas_accounts check              只看不改：和清单不一样的地方（有就退出码 1）
python -m atlas_accounts rotate report kms  换这几个服务的数据库、Redis、对象存储口令，不停服务
python -m atlas_accounts rotate --all       全部换一遍（定时任务每季度跑一次）
python -m atlas_accounts seal               全部服务都换成自己的账号之后：数据库管理员改用随机口令，
                                            不带账号连 Redis 的只许 PING
python -m atlas_accounts seal --undo        退回用公用账号的旧版本之前先跑它
"""

from __future__ import annotations

import argparse
import asyncio
import sys

from atlas_kube import KubeApi

from .manager import AccountManager, RotationIncomplete
from .postgres import PostgresAccounts
from .redis import RedisAccounts
from .settings import AccountsSettings
from .storage import StorageAccounts
from .vault import Credential, KubeVault


async def _postgres(settings: AccountsSettings) -> PostgresAccounts:
    """先用正式的管理员口令；还没换过（刚装好）就用初始的。"""
    initial = settings.database_initial_password.get_secret_value()
    await PostgresAccounts(settings.database_url, initial).wait_ready()
    if settings.database_admin_password is not None:
        admin = PostgresAccounts(
            settings.database_url, settings.database_admin_password.get_secret_value()
        )
        if await admin.reachable():
            return admin
    first = PostgresAccounts(settings.database_url, initial)
    if not await first.reachable():
        raise RuntimeError("数据库管理员的口令不对：正式的和初始的都登录不了")
    return first


async def _redis(settings: AccountsSettings) -> RedisAccounts:
    if settings.redis_admin_password is None:
        raise RuntimeError("没有配 Redis 管理员口令（accounts.secrets/redis_admin_password）")
    redis = RedisAccounts(settings.redis_url, settings.redis_admin_password.get_secret_value())
    await redis.wait_ready()
    if await redis.bootstrap():
        print("已建 Redis 管理员账号")
    return redis


async def _storage(settings: AccountsSettings) -> StorageAccounts | None:
    if settings.storage_url is None:
        return None
    user, password = settings.storage_admin_user, settings.storage_admin_password
    if user is None or password is None:
        raise RuntimeError("没有配对象存储管理员（accounts.secrets/storage_admin_user、_password）")
    admin = Credential(user.get_secret_value(), password.get_secret_value())
    storage = StorageAccounts(settings.storage_url, settings.storage_bucket, admin)
    await storage.wait_ready()
    return storage


async def _run(args: argparse.Namespace) -> int:
    settings = AccountsSettings()
    postgres, redis = await _postgres(settings), await _redis(settings)
    if args.command == "seal":
        return await _seal(settings, postgres, redis, undo=args.undo)
    api = KubeApi.in_cluster()
    try:
        manager = AccountManager(
            settings.services,
            postgres=postgres,
            redis=redis,
            storage=await _storage(settings),
            storage_clients=settings.storage_clients,
            vault=KubeVault(api.namespace(settings.secret_namespace)),
        )
        if args.command == "check":
            problems = await manager.check()
            print("\n".join(problems) or "账号和清单一致")
            return 1 if problems else 0
        if args.command == "rotate":
            await manager.rotate(list(settings.services) if args.all else args.services)
            return 0
        await manager.apply()
        # 逐个：两三个库，不归清单管的
        for database in settings.closed_databases:
            await postgres.close_database(database)
        return 0
    finally:
        await api.aclose()


async def _seal(
    settings: AccountsSettings, postgres: PostgresAccounts, redis: RedisAccounts, *, undo: bool
) -> int:
    if undo:
        await postgres.set_admin_password(settings.database_initial_password.get_secret_value())
        await redis.unseal()
        print("已放开：数据库管理员改回初始口令，Redis 不带账号也能用")
        return 0
    if settings.database_admin_password is None:
        raise RuntimeError("没有配数据库管理员口令（accounts.secrets/database_admin_password）")
    await postgres.set_admin_password(settings.database_admin_password.get_secret_value())
    await redis.seal()
    print("已收紧：数据库管理员改用随机口令，不带账号连 Redis 的只许 PING")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m atlas_accounts")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("apply", help="照清单建库、建账号、授权")
    commands.add_parser("check", help="只看不改")
    rotate = commands.add_parser("rotate", help="换口令，不停服务")
    rotate.add_argument("services", nargs="*")
    rotate.add_argument("--all", action="store_true", help="清单里的全部")
    seal = commands.add_parser("seal", help="收回公用账号")
    seal.add_argument("--undo", action="store_true", help="放开（退回旧版本之前）")
    args = parser.parse_args(argv)
    if args.command == "rotate" and bool(args.services) == args.all:
        rotate.error("写服务的名字，或者 --all，二选一")
    try:
        return asyncio.run(_run(args))
    except (RuntimeError, ValueError, RotationIncomplete) as exc:
        print(f"✗ {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
