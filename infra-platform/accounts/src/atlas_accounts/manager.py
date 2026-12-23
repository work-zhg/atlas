"""照清单核对账号、换口令。

换数据库口令不停服务：每个服务有 a、b 两个运行账号，平时只用一个。

    1. 给闲着的 b 设新口令，登录试一次
    2. Secret 改成 b。约一分钟内各副本挂着的文件都变了，新建的连接用 b
    3. 旧连接到了寿命自己收掉（连接池里一个连接最多活 30 分钟），a 的连接数归零
    4. 停用 a。下次就是从 b 换回 a

对象存储也是 a、b 两个轮流用，但没有长连接：做完第 2 步，等各副本都换过来，a 就能停用。

★ 哪一步断了都不影响服务：Secret 没改之前没人用 b；a 停用之前两个都能用。重跑一次接着来。
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Mapping, Sequence

from .postgres import PostgresAccounts, Roles
from .redis import RedisAccounts
from .scram import new_password
from .settings import ServiceAccounts, StorageGrant
from .storage import StorageAccounts, pair
from .vault import (
    Credential,
    Vault,
    database_secret,
    migrate_secret,
    redis_secret,
    storage_secret,
)

__all__ = ["AccountManager", "RotationIncomplete"]

#: Secret 改了以后，各副本挂着的文件多久一定都换过来（kubelet 一分钟同步一次，它的缓存再加一分钟）
_SETTLE_S = 150
#: 旧账号的连接最多等多久：连接寿命 30 分钟，加上跑着的长查询
_DRAIN_S = 45 * 60


class RotationIncomplete(Exception):
    """口令已经换好、服务在用新的，但旧账号还有连接没收掉。"""


class AccountManager:
    def __init__(
        self,
        services: dict[str, ServiceAccounts],
        *,
        postgres: PostgresAccounts,
        redis: RedisAccounts | None,
        storage: StorageAccounts | None = None,
        storage_clients: Mapping[str, StorageGrant] | None = None,
        vault: Vault,
        say: Callable[[str], None] = print,
        settle_s: float = _SETTLE_S,
        drain_s: float = _DRAIN_S,
        poll_s: float = 60,
    ) -> None:
        self._services = services
        self._pg = postgres
        self._redis = redis
        self._storage = storage
        self._storage_clients = dict(storage_clients or {})
        self._vault = vault
        self._say = say
        self._settle_s, self._drain_s, self._poll_s = settle_s, drain_s, poll_s

    # ------------------------------------------------------------ 核对

    async def apply(self) -> None:
        """每个服务的库、账号、权限、口令都照清单对齐。可以重复跑。"""
        async with self._pg.exclusive(self._waiting):
            # 逐个：每个服务是一个库，要各自连上去改权限；十几个服务，部署时跑一次
            for name, spec in self._services.items():
                await self._align(name, spec)
            # 逐个：MinIO 的策略、账号都是一条命令管一个；只有两三个
            for name, grant in self._storage_clients.items():
                await self._storage_login(name, grant)
                self._say(f"✓ {name}（对象存储）")

    def _waiting(self) -> None:
        self._say("另一个账号任务正在改，等它改完")

    async def _align(self, name: str, spec: ServiceAccounts) -> None:
        for line in await self._pg.ensure(name, spec):
            self._say(f"  {name}：已补上或改正 —— {line}")
        left = await self._pg.inspect(name, spec)
        if left:
            raise RuntimeError(f"{name} 的数据库账号改完还是不对：{'；'.join(left)}")
        await self._runtime_login(name, spec)
        await self._migrate_login(name, spec)
        if spec.redis is not None:
            await self._redis_login(name, spec)
        if spec.storage is not None:
            await self._storage_login(name, spec.storage)
        self._say(f"✓ {name}")

    async def _runtime_login(self, name: str, spec: ServiceAccounts) -> None:
        roles = Roles(name)
        current = await self._vault.read(database_secret(name))
        if current is None or current.username not in roles.runtime:
            current = Credential(roles.runtime[0], new_password())
            await self._pg.enable(current)
            await self._vault.write(database_secret(name), current)
        elif not await self._pg.works(spec.database, current):
            # 库是新装的，或从备份恢复的：以 Secret 里的为准
            await self._pg.enable(current)
        idle = roles.other(current.username)
        if not (await self._pg.connections([idle]))[idle].count:
            await self._pg.disable(idle)

    async def _migrate_login(self, name: str, spec: ServiceAccounts) -> None:
        current = await self._vault.read(migrate_secret(name))
        if current is None:
            current = Credential(Roles(name).migrate, new_password())
            await self._pg.enable(current)
            await self._vault.write(migrate_secret(name), current)
        elif not await self._pg.works(spec.database, current):
            await self._pg.enable(current)

    async def _redis_login(self, name: str, spec: ServiceAccounts) -> None:
        assert self._redis is not None and spec.redis is not None
        current = await self._vault.read(redis_secret(name)) or Credential(name, new_password())
        await self._redis.ensure(name, spec.redis, current.password)
        await self._vault.write(redis_secret(name), current)

    async def _storage_login(self, name: str, grant: StorageGrant) -> None:
        if self._storage is None:
            return
        if await self._storage.ensure(name, grant):
            self._say(f"  {name}：对象存储的权限照清单改了")
        current = await self._vault.read(storage_secret(name))
        if current is None or current.username not in pair(name):
            current = Credential(pair(name)[0], new_password())
            await self._storage.enable(name, current)
            await self._vault.write(storage_secret(name), current)
        elif not await self._storage.works(current):
            # 对象存储是新装的，或从备份恢复的：以 Secret 里的为准
            await self._storage.enable(name, current)
        idle = _other(name, current.username)
        if await self._storage.enabled(idle):
            # 上次换口令停在半路：可能刚写完 Secret，等各副本都换过来再停
            self._say(
                f"  {name}：上次换对象存储的口令没收尾，等 {self._settle_s:.0f} 秒再停用 {idle}"
            )
            await asyncio.sleep(self._settle_s)
            await self._storage.disable(idle)

    async def check(self) -> list[str]:
        """只看不改：和清单不一样的地方。"""
        out = []
        # 逐个：每个服务一个库，要各自连上去看
        for name, spec in self._services.items():
            out += [f"{name}：{line}" for line in await self._pg.inspect(name, spec)]
            login = await self._vault.read(database_secret(name))
            if login is None or not await self._pg.works(spec.database, login):
                out.append(f"{name}：Secret {database_secret(name)} 里的账号登录不了")
        if self._storage is None:
            return out
        # 逐个：MinIO 一次只答一个策略、一个账号
        for name, grant in self._grants().items():
            if not await self._storage.matches(name, grant):
                out.append(f"{name}：对象存储的权限和清单不一样")
            login = await self._vault.read(storage_secret(name))
            if login is None or not await self._storage.works(login):
                out.append(f"{name}：Secret {storage_secret(name)} 里的账号登录不了")
        return out

    def _grants(self) -> dict[str, StorageGrant]:
        """清单里要碰对象存储的，全部。"""
        services = {n: s.storage for n, s in self._services.items() if s.storage is not None}
        return {**services, **self._storage_clients}

    # ------------------------------------------------------------ 换口令

    async def rotate(self, names: Sequence[str]) -> None:
        unknown = [n for n in names if n not in self._services]
        if unknown:
            raise ValueError(f"清单里没有 {'、'.join(unknown)}")
        retiring: dict[str, str] = {}
        async with self._pg.exclusive(self._waiting):
            # 逐个：每个服务是独立的一次切换，前一个切好了才动下一个
            for name in names:
                old = await self._switch_database(name)
                retiring[old] = name
                await self._switch_redis(name)
                await self._switch_storage(name)
            self._say(f"等各副本换到新口令（{self._settle_s:.0f} 秒）")
            await asyncio.sleep(self._settle_s)
            # 逐个：每个服务是 Redis、对象存储里各自的一个用户，一条命令只能改一个
            for name in names:
                await self._retire_redis(name)
                await self._retire_storage(name)
        # 等旧连接收完要半个多小时，不占着锁：这期间部署照常跑，它不会动还有连接的账号
        self._say("新口令都用上了，等旧账号的连接收完（连接最长用 30 分钟）")
        await self._drain(retiring)

    async def _switch_database(self, name: str) -> str:
        """换到闲着的那个账号上。返回旧账号的名字。"""
        spec, roles = self._services[name], Roles(name)
        old = await self._vault.read(database_secret(name))
        if old is None:
            raise RuntimeError(f"{name} 还没有账号，先跑 apply")
        idle = roles.other(old.username)
        busy = (await self._pg.connections([idle]))[idle]
        if busy.count:
            raise RuntimeError(
                f"{name} 上一次换口令还没收尾：{idle} 还有 {busy.count} 个连接"
                f"（{'、'.join(busy.clients)}），这些副本重启后再换"
            )
        new = Credential(idle, new_password())
        await self._pg.enable(new)
        if not await self._pg.works(spec.database, new):
            await self._pg.disable(idle)
            raise RuntimeError(
                f"{name} 的新账号 {idle} 登录不了，没有切换，服务照常用 {old.username}"
            )
        await self._vault.write(database_secret(name), new)
        self._say(f"{name}：数据库换到 {new.username}")
        return old.username

    async def _switch_redis(self, name: str) -> None:
        grant = self._services[name].redis
        if grant is None or self._redis is None:
            return
        old = await self._vault.read(redis_secret(name))
        new = Credential(name, new_password())
        await self._redis.ensure(name, grant, *([old.password] if old else []), new.password)
        await self._vault.write(redis_secret(name), new)
        self._say(f"{name}：Redis 换了新口令")

    async def _retire_redis(self, name: str) -> None:
        grant = self._services[name].redis
        current = await self._vault.read(redis_secret(name)) if grant else None
        if grant and current and self._redis:
            await self._redis.ensure(name, grant, current.password)

    async def _switch_storage(self, name: str) -> None:
        if self._storage is None or self._services[name].storage is None:
            return
        old = await self._vault.read(storage_secret(name))
        if old is None:
            raise RuntimeError(f"{name} 还没有对象存储的账号，先跑 apply")
        new = Credential(_other(name, old.username), new_password())
        await self._storage.enable(name, new)
        if not await self._storage.works(new):
            await self._storage.disable(new.username)
            raise RuntimeError(
                f"{name} 的新账号 {new.username} 登录不了对象存储，没有切换，"
                f"服务照常用 {old.username}"
            )
        await self._vault.write(storage_secret(name), new)
        self._say(f"{name}：对象存储换到 {new.username}")

    async def _retire_storage(self, name: str) -> None:
        if self._storage is None or self._services[name].storage is None:
            return
        current = await self._vault.read(storage_secret(name))
        if current is not None:
            await self._storage.disable(_other(name, current.username))

    async def _drain(self, retiring: dict[str, str]) -> None:
        """旧账号的连接归零一个，停用一个。"""
        deadline = asyncio.get_running_loop().time() + self._drain_s
        waiting = dict(retiring)
        while True:
            now = await self._pg.connections(list(waiting))
            idle = [role for role, c in now.items() if not c.count]
            await self._pg.disable(*idle)
            for role in idle:
                self._say(f"{waiting.pop(role)}：换好了，{role} 已停用")
            if not waiting:
                return
            if asyncio.get_running_loop().time() > deadline:
                raise RotationIncomplete(
                    "服务已经在用新口令，但旧账号还有连接没收掉，没有停用："
                    + "；".join(
                        f"{role} {now[role].count} 个（{'、'.join(now[role].clients)}）"
                        for role in waiting
                    )
                    + "。这些副本重启后再跑一次 apply，就会停用"
                )
            await asyncio.sleep(self._poll_s)


def _other(name: str, user: str) -> str:
    """对象存储的两个账号里，另一个。"""
    a, b = pair(name)
    return b if user == a else a
