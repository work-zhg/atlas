from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable, Sequence
from typing import Any, TypeVar
from uuid import UUID

from atlas_kmsclient import KmsClient, KmsError

from ..i18n import t
from ..params import Params
from .dialects import DbError, DbErrorKind, DbSession, Dialect, Driver, Pool, Rows
from .guard import AddressGuard, UnresolvableAddress, UnsafeAddress
from .model import Connection, DbKind
from .slots import QuerySlots

__all__ = ["QueryRunner", "hide_address"]

logger = logging.getLogger(__name__)

T = TypeVar("T")

CONNECT_TIMEOUT_S = 10.0
SCHEMA_TTL_S = 60.0


_TELLS_ADDRESS = frozenset(
    {DbErrorKind.UNREACHABLE, DbErrorKind.AUTH_FAILED, DbErrorKind.NO_DATABASE, DbErrorKind.FAILED}
)


def hide_address(conn: Connection, exc: DbError) -> DbError:
    if not conn.provided or exc.kind not in _TELLS_ADDRESS:
        return exc
    logger.warning("平台提供的数据源 %s 出错（%s）：%s", conn.conn_uuid, exc.kind, exc.message)
    return DbError(
        exc.kind,
        t("db.failed") if exc.kind is DbErrorKind.FAILED else t("source.willRecover"),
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
        self._closing: set[asyncio.Future[None]] = set()

    def driver(self, kind: DbKind | str) -> Driver[Any]:
        return self._drivers[DbKind(kind)]

    def dialect(self, kind: DbKind | str) -> Dialect:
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
        dialect = self.dialect(conn.kind)

        async def fetch(session: DbSession, timeout_s: int) -> Rows:
            return await dialect.run(session, sql, params, timeout_s=timeout_s)

        return await self.query(conn, fetch, system=system)

    async def query(
        self, conn: Connection, fn: Callable[[Any, int], Awaitable[T]], *, system: Params
    ) -> T:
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
            raise DbError(DbErrorKind.TIMEOUT, t("db.queryTimeout")) from exc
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
            raise DbError(DbErrorKind.TIMEOUT, t("db.schemaTimeout")) from exc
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
            await self.drop(conn.conn_uuid)
            raise DbError(DbErrorKind.REVOKED, t("source.disabled"))
        key = (conn.conn_uuid, conn.row_version)
        pool = self._pools.get(key)
        if pool is not None:
            return pool
        lock = self._locks.setdefault(conn.conn_uuid, asyncio.Lock())
        async with lock:
            pool = self._pools.get(key)
            if pool is not None:
                return pool
            for old in [k for k in self._pools if k[0] == conn.conn_uuid]:
                stale = self._pools.pop(old)
                task = asyncio.ensure_future(stale.close())
                self._closing.add(task)
                task.add_done_callback(self._closing.discard)
            ip = await self.pinned(conn, system)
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
            logger.warning("解密数据源密码失败：%s", exc)
            raise DbError(DbErrorKind.UNREACHABLE, t("source.passwordUnreadable")) from exc

    async def drop(self, conn_uuid: UUID) -> None:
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
                logger.warning("关闭数据源连接池失败", exc_info=True)
