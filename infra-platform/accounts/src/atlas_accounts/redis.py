"""Redis 的账号：每个服务一个，只能碰自己前缀下的键和频道。

    atlas-admin   管理员，只有这个任务用
    <服务>        读写自己的键；清库、列全部键、改配置这类命令一律没有
    default       不带账号连上来的。切换完成后（seal）只剩 PING，给探针用

★ 一个账号可以同时有两个有效口令：换口令是「先加新的、等各副本都换过来、再去掉旧的」，
  不用两个账号轮换。
★ 账号存在 Redis 的 ACL 文件里，重启后还在；没配文件的（有的本机环境）重启后要重跑一次。
"""

from __future__ import annotations

import asyncio

from redis.asyncio import Redis
from redis.exceptions import AuthenticationError, ConnectionError, NoPermissionError, ResponseError

from .settings import RedisGrant
from .vault import Credential

__all__ = ["ADMIN", "RedisAccounts"]

ADMIN = "atlas-admin"

#: 服务能用的命令：全部，去掉危险的（清库、列全部键、调试、改配置……）和管理类的；
#: SCAN 会把别人的键名也列出来。INFO 是危险类里唯一用得到的（任务队列、连接池看版本）
_COMMANDS = ("+@all", "-@dangerous", "-@admin", "-scan", "+info")
_OPEN = ("on", "nopass", "allkeys", "allchannels", "+@all")
#: 探针只需要 PING；其余几个是客户端一连上就会发的
_SEALED = ("on", "nopass", "resetkeys", "resetchannels", "-@all", "+ping", "+hello", "+quit")


class RedisAccounts:
    def __init__(self, url: str, admin_password: str) -> None:
        self._url = url
        self._password = admin_password

    async def _run(self, *command: str) -> object:
        client = Redis.from_url(
            self._url, username=ADMIN, password=self._password, decode_responses=True
        )
        try:
            return await client.execute_command(*command)
        finally:
            await client.aclose()

    async def bootstrap(self) -> bool:
        """管理员账号还没有就建。返回是不是新建的。

        刚装好的 Redis 不带账号也能管理，只有这时候建得了。"""
        try:
            await self._run("PING")
            return False
        except (AuthenticationError, ResponseError):
            pass
        client = Redis.from_url(self._url, decode_responses=True)
        try:
            await client.execute_command(
                "ACL", "SETUSER", ADMIN, "reset", *_OPEN, "resetpass", f">{self._password}"
            )
        except (NoPermissionError, AuthenticationError) as exc:
            raise RuntimeError(
                "Redis 已经收紧，但管理员口令对不上：Secret 里的口令和 Redis 里的不是同一个"
            ) from exc
        finally:
            await client.aclose()
        await self._save()
        return True

    async def ensure(self, service: str, grant: RedisGrant, *passwords: str) -> bool:
        """照清单设这个服务的账号，返回有没有变化。

        passwords：现在有效的口令，换口令的中途是两个。"""
        before = await self._run("ACL", "GETUSER", service)
        await self._run(
            "ACL",
            "SETUSER",
            service,
            "reset",
            "on",
            *(f"~{k}" for k in grant.keys),
            *(f"&{c}" for c in grant.channels),
            *_COMMANDS,
            *(f">{p}" for p in passwords),
        )
        await self._save()
        return before != await self._run("ACL", "GETUSER", service)

    async def works(self, credential: Credential) -> bool:
        client = Redis.from_url(
            self._url, username=credential.username, password=credential.password
        )
        try:
            await client.execute_command("PING")
        except AuthenticationError:
            return False
        finally:
            await client.aclose()
        return True

    async def seal(self) -> None:
        """不带账号连上来的，只许 PING。"""
        await self._run("ACL", "SETUSER", "default", "reset", *_SEALED)
        await self._save()

    async def unseal(self) -> None:
        await self._run("ACL", "SETUSER", "default", "reset", *_OPEN)
        await self._save()

    async def _save(self) -> None:
        try:
            await self._run("ACL", "SAVE")
        except ResponseError as exc:
            if "not configured to use an ACL file" not in str(exc):
                raise
            print("  注意：这个 Redis 没配 ACL 文件，重启后账号会丢，要重跑一次")

    async def wait_ready(self, timeout_s: float = 60) -> None:
        deadline = asyncio.get_running_loop().time() + timeout_s
        while True:
            client = Redis.from_url(self._url)
            try:
                await client.execute_command("PING")
                return
            except (AuthenticationError, NoPermissionError):
                return  # 连得上，只是要账号
            except ConnectionError:
                if asyncio.get_running_loop().time() > deadline:
                    raise
                await asyncio.sleep(2)
            finally:
                await client.aclose()
