from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

import aiomysql
import pymysql

from ..errors import link_reason
from ..i18n import t
from .accounts import Accounts
from .model import WarehouseError, WarehouseErrorKind, WarehouseRole

__all__ = ["WarehouseClient", "literal", "translate"]

logger = logging.getLogger(__name__)

CONNECT_TIMEOUT_S = 10

_AUTH_CODES = frozenset({1044, 1045, 5203})
_LOST_CODES = frozenset({2003, 2005, 2006, 2013, 2014, 2055})


def literal(value: str) -> str:
    return "'" + pymysql.converters.escape_string(value) + "'"


def translate(exc: BaseException) -> WarehouseError:
    if isinstance(exc, WarehouseError):
        return exc
    code = exc.args[0] if exc.args and isinstance(exc.args[0], int) else None
    message = str(exc.args[1]) if len(exc.args) > 1 else str(exc) or type(exc).__name__
    if code in _AUTH_CODES:
        return WarehouseError(WarehouseErrorKind.AUTH, t("warehouse.denied", message=message), code)
    own = isinstance(exc, pymysql.err.MySQLError)
    if code in _LOST_CODES or not own:
        reason = link_reason(exc.__cause__ if own else exc)
        return WarehouseError(
            WarehouseErrorKind.UNREACHABLE, t("warehouse.unreachable", reason=reason), code
        )
    return WarehouseError(WarehouseErrorKind.REJECTED, message, code)


class WarehouseClient:
    def __init__(self, host: str, port: int, accounts: Accounts, *, pool_size: int = 8) -> None:
        self.host = host
        self.port = port
        self._accounts = accounts
        self._size = pool_size
        self._pools: dict[WarehouseRole, aiomysql.Pool] = {}
        self._locks = {role: asyncio.Lock() for role in WarehouseRole}

    async def _pool(self, role: WarehouseRole) -> aiomysql.Pool:
        async with self._locks[role]:
            pool = self._pools.get(role)
            if pool is None:
                who = await self._accounts.get(role)
                pool = await aiomysql.create_pool(
                    host=self.host,
                    port=self.port,
                    user=who.account,
                    password=who.password,
                    minsize=0,
                    maxsize=self._size,
                    pool_recycle=300,
                    connect_timeout=CONNECT_TIMEOUT_S,
                    autocommit=True,
                    charset="utf8mb4",
                )
                self._pools[role] = pool
            return pool

    @asynccontextmanager
    async def connection(self, role: WarehouseRole) -> AsyncIterator[aiomysql.Connection]:
        try:
            pool = await self._pool(role)
            conn = await pool.acquire()
        except Exception as exc:
            error = translate(exc)
            if error.kind is WarehouseErrorKind.AUTH:
                await self._discard(role)
            raise error from exc
        try:
            yield conn
        except asyncio.CancelledError:
            conn.close()
            raise
        except Exception as exc:
            raise translate(exc) from exc
        finally:
            pool.release(conn)

    async def _discard(self, role: WarehouseRole) -> None:
        pool = self._pools.pop(role, None)
        if pool is not None:
            pool.terminate()
            await pool.wait_closed()

    async def query(self, role: WarehouseRole, sql: str) -> list[dict[str, Any]]:
        async with self.connection(role) as conn, conn.cursor(aiomysql.DictCursor) as cur:
            await cur.execute(sql)
            return list(await cur.fetchall() or [])

    async def scalar(self, role: WarehouseRole, sql: str) -> Any:
        rows = await self.query(role, sql)
        return next(iter(rows[0].values())) if rows else None

    async def execute(self, role: WarehouseRole, *statements: str) -> None:
        async with self.connection(role) as conn, conn.cursor() as cur:
            # 逐个：语句有先后，建了库才能建视图
            for sql in statements:
                await cur.execute(sql)

    async def aclose(self) -> None:
        # 逐个：每个角色一个连接池，最多三个
        for role in list(self._pools):
            await self._discard(role)
