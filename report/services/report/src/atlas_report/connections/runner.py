"""QueryRunner：在一个分析库上只读执行一条查询（c4-model/report/code-connections.html）。

    run      关系库：一条生成好的 SQL
    query    任何库：排队、连接、超时都一样，怎么查由调用方给（指标库用它发 PromQL）

    占槽位 → 从连接池取连接（池子没有就查 IP、解密密码、新建）→ 只读 → 超时 → 取回结果
    错误分成排队（Busy）、超时、连不上、字段不存在几种（DbError.kind），交给取数领域翻译

★ 连接池按（连接、版本）分：改了地址或密码版本就变，旧池不再被取用、随即关掉。
  密码只在建新池时解密，明文不在进程里留存。
★ 平台提供的连接，报错里不带库的原话：里面有地址和账号，企业不该看到；原话只进日志。
★ 进程级共享（组合根持有），所以只收已经读出来的 Connection（按企业过滤过），自己不读库。
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable, Sequence
from typing import Any, TypeVar
from uuid import UUID

from atlas_kmsclient import KmsClient, KmsError

from ..params import Params
from .dialects import DbError, DbErrorKind, DbSession, Dialect, Driver, Pool, Rows
from .guard import AddressGuard, UnresolvableAddress, UnsafeAddress
from .model import Connection, DbKind
from .slots import QuerySlots

__all__ = ["QueryRunner", "hide_address"]

logger = logging.getLogger(__name__)

T = TypeVar("T")

#: 建连接、读表结构的超时（秒）
CONNECT_TIMEOUT_S = 10.0
#: 表结构在进程里缓存多久（秒）：建数据集、编辑器打开时不用每次都去库里读
SCHEMA_TTL_S = 60.0


#: 这几种报错的原话里会有地址、账号
_TELLS_ADDRESS = frozenset(
    {DbErrorKind.UNREACHABLE, DbErrorKind.AUTH_FAILED, DbErrorKind.NO_DATABASE, DbErrorKind.FAILED}
)


def hide_address(conn: Connection, exc: DbError) -> DbError:
    """给企业看的报错：平台提供的连接换成一句不带地址的话，原话记日志。"""
    if not conn.provided or exc.kind not in _TELLS_ADDRESS:
        return exc
    logger.warning("平台提供的分析库 %s 出错（%s）：%s", conn.conn_uuid, exc.kind, exc.message)
    return DbError(
        exc.kind,
        "这次查询没有成功"
        if exc.kind is DbErrorKind.FAILED
        else "暂时连不上。它由平台提供，平台恢复后会自动好，不用你处理",
    )


class QueryRunner:
    def __init__(
        self,
        drivers: dict[DbKind, Driver[Any]],
        guard: AddressGuard,
        kms: KmsClient,
        slots: QuerySlots,
    ) -> None:
        self._drivers = drivers
        self._guard = guard
        self._kms = kms
        self._slots = slots
        self._pools: dict[tuple[UUID, int], Pool[Any]] = {}
        self._locks: dict[UUID, asyncio.Lock] = {}
        self._schema: dict[tuple[UUID, int, str], tuple[float, Any]] = {}
        #: 正在关的旧池子（留着引用，免得任务被回收）
        self._closing: set[asyncio.Future[None]] = set()

    def driver(self, kind: DbKind | str) -> Driver[Any]:
        return self._drivers[DbKind(kind)]

    def dialect(self, kind: DbKind | str) -> Dialect:
        """关系库的 SQL 写法。指标库没有：入口按 Connection.sql 先判过，走到这里是代码写错了。"""
        driver = self.driver(kind)
        if not isinstance(driver, Dialect):
            raise TypeError(f"{kind} 不是用 SQL 查的")
        return driver

    async def run(
        self,
        conn: Connection,
        sql: str,
        params: Sequence[Any],
        *,
        system: Params,
    ) -> Rows:
        """只读执行一条生成好的 SQL。"""
        dialect = self.dialect(conn.kind)

        async def fetch(session: DbSession, timeout_s: int) -> Rows:
            return await dialect.run(session, sql, params, timeout_s=timeout_s)

        return await self.query(conn, fetch, system=system)

    async def query(
        self, conn: Connection, fn: Callable[[Any, int], Awaitable[T]], *, system: Params
    ) -> T:
        """占一个槽位、取一个连接来查；fn 收到连接和超时（秒）。超时按这个库的设置
        （不超过系统参数）。"""
        limits = conn.limits().clamp(system)
        slot = await self._slots.acquire(
            conn.tenant_uuid, conn.conn_uuid, limits.max_concurrent, wait_s=system.slot_wait_s
        )
        try:
            async with slot:
                pool = await self._pool(conn, system)
                async with pool.acquire() as session:
                    return await asyncio.wait_for(
                        fn(session, limits.timeout_s), timeout=limits.timeout_s + 5
                    )
        except TimeoutError as exc:
            raise DbError(DbErrorKind.TIMEOUT, "查询超时") from exc
        except DbError as exc:
            raise hide_address(conn, exc) from exc

    async def metadata(
        self,
        conn: Connection,
        fn: Callable[[Dialect, DbSession], Awaitable[T]],
        *,
        system: Params,
        cache_key: str | None = None,
    ) -> T:
        """读表结构这类轻量查询：走连接池，不占取数槽位。cache_key 给了就在进程里缓存一会儿。"""
        if cache_key is not None:
            hit = self._schema.get((conn.conn_uuid, conn.row_version, cache_key))
            if hit and hit[0] > time.monotonic():
                return hit[1]
        dialect = self.dialect(conn.kind)
        try:
            pool = await self._pool(conn, system)
            async with pool.acquire() as session:
                value = await asyncio.wait_for(fn(dialect, session), timeout=CONNECT_TIMEOUT_S * 3)
        except TimeoutError as exc:
            raise DbError(DbErrorKind.TIMEOUT, "读表结构超时") from exc
        except DbError as exc:
            raise hide_address(conn, exc) from exc
        if cache_key is not None:
            if len(self._schema) > 5_000:
                self._schema.clear()
            self._schema[(conn.conn_uuid, conn.row_version, cache_key)] = (
                time.monotonic() + SCHEMA_TTL_S,
                value,
            )
        return value

    def forget_schema(self, conn_uuid: UUID) -> None:
        for key in [k for k in self._schema if k[0] == conn_uuid]:
            self._schema.pop(key, None)

    async def _pool(self, conn: Connection, system: Params) -> Pool[Any]:
        if conn.revoked:
            # 撤销过了：别的副本上一次开的池子也在这里关掉
            await self.drop(conn.conn_uuid)
            raise DbError(DbErrorKind.REVOKED, "已被平台停用")
        key = (conn.conn_uuid, conn.row_version)
        pool = self._pools.get(key)
        if pool is not None:
            return pool
        lock = self._locks.setdefault(conn.conn_uuid, asyncio.Lock())
        async with lock:
            pool = self._pools.get(key)
            if pool is not None:
                return pool
            # 同一个连接的旧版本池子作废
            for old in [k for k in self._pools if k[0] == conn.conn_uuid]:
                stale = self._pools.pop(old)
                task = asyncio.ensure_future(stale.close())
                self._closing.add(task)
                task.add_done_callback(self._closing.discard)
            ip = await self.pinned(conn, system)
            # 不用登录的指标库没有密码
            password = await self._password(conn.password_kms) if conn.password_kms else ""
            pool = await self.driver(conn.kind).open_pool(
                ip,
                conn.spec(),
                password,
                max_size=conn.limits().clamp(system).max_concurrent,
                timeout=CONNECT_TIMEOUT_S,
            )
            self._pools[key] = pool
            return pool

    async def pinned(self, conn: Connection, system: Params) -> str:
        try:
            if conn.provided:
                return await self._guard.resolved(conn.host)
            return await self._guard.pinned(
                conn.host, system.denied_networks, system.allowed_networks
            )
        except UnsafeAddress as exc:
            raise DbError(DbErrorKind.UNREACHABLE, str(exc)) from exc
        except UnresolvableAddress as exc:
            raise DbError(DbErrorKind.UNREACHABLE, str(exc)) from exc

    async def _password(self, ciphertext: str) -> str:
        try:
            return (await self._kms.decrypt(ciphertext)).get_secret_value()
        except KmsError as exc:
            logger.warning("解密分析库密码失败：%s", exc)
            raise DbError(
                DbErrorKind.UNREACHABLE, "分析库的密码暂时解不开（密钥管理不可用）"
            ) from exc

    async def drop(self, conn_uuid: UUID) -> None:
        """连接删了：关掉它的池子。"""
        for key in [k for k in self._pools if k[0] == conn_uuid]:
            await self._pools.pop(key).close()
        self.forget_schema(conn_uuid)

    async def aclose(self) -> None:
        pools = list(self._pools.values())
        self._pools.clear()
        for p in pools:
            try:
                await p.close()
            except Exception:
                logger.warning("关闭分析库连接池失败", exc_info=True)
