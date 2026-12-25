from __future__ import annotations

import asyncio

from redis.asyncio import Redis
from redis.exceptions import AuthenticationError, ConnectionError, NoPermissionError, ResponseError

from .settings import RedisGrant
from .vault import Credential

__all__ = ["ADMIN", "RedisAccounts"]

ADMIN = "atlas-admin"

_COMMANDS = ("+@all", "-@dangerous", "-@admin", "-scan", "+info")
_OPEN = ("on", "nopass", "allkeys", "allchannels", "+@all")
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
                return
            except ConnectionError:
                if asyncio.get_running_loop().time() > deadline:
                    raise
                await asyncio.sleep(2)
            finally:
                await client.aclose()
