from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any, Protocol

import aiomysql
import pymysql
from pydantic import SecretStr

from ..errors import Unavailable
from ..i18n import t
from .query import Statement

__all__ = ["Login", "StarRocks", "TenantReader", "TenantWarehouse", "Unreadable", "Why"]

logger = logging.getLogger(__name__)

CONNECT_TIMEOUT_S = 5
GRACE_S = 3

_DENIED = frozenset({1044, 1045, 1142, 1143, 1227, 5203})
_UNREACHABLE = frozenset({2003, 2005, 2006, 2013, 2014, 2055})


class Why(StrEnum):
    UNREACHABLE = "unreachable"
    DENIED = "denied"
    TIMEOUT = "timeout"
    REFUSED = "refused"


_SAID = {
    Why.UNREACHABLE: t("warehouse.unreachable"),
    Why.DENIED: t("warehouse.denied"),
    Why.TIMEOUT: t("warehouse.timeout"),
    Why.REFUSED: t("warehouse.refused"),
}


class Unreadable(Unavailable):
    def __init__(self, why: Why) -> None:
        super().__init__("BUSINESS_DATA_UNAVAILABLE", t("warehouse.unavailable"))
        self.why = why

    @property
    def cause(self) -> str:
        return _SAID[self.why]


@dataclass(frozen=True)
class Login:
    host: str
    port: int
    database: str
    account: str
    password: SecretStr = field(repr=False)


class TenantReader(Protocol):
    async def rows(self, statement: Statement) -> list[tuple[Any, ...]]: ...


class TenantWarehouse(Protocol):
    def open(self, login: Login) -> AbstractAsyncContextManager[TenantReader]: ...


class _Session:
    def __init__(self, conn: aiomysql.Connection, timeout_s: int) -> None:
        self._conn = conn
        self._timeout_s = timeout_s

    async def rows(self, statement: Statement) -> list[tuple[Any, ...]]:
        try:
            async with asyncio.timeout(self._timeout_s + GRACE_S):
                async with self._conn.cursor(aiomysql.SSCursor) as cur:
                    await cur.execute(statement.sql, statement.params)
                    return [tuple(r) for r in await cur.fetchmany(statement.limit)]
        except TimeoutError as exc:
            self._conn.close()
            raise Unreadable(Why.TIMEOUT) from exc
        except (pymysql.err.MySQLError, OSError) as exc:
            raise _translate(exc) from exc


class StarRocks:
    def __init__(self, timeout_s: Callable[[], int], *, parallel: int) -> None:
        self._timeout_s = timeout_s
        self._gate = asyncio.Semaphore(parallel)

    @asynccontextmanager
    async def open(self, login: Login) -> AsyncIterator[TenantReader]:
        timeout_s = self._timeout_s()
        async with self._gate:
            try:
                async with asyncio.timeout(CONNECT_TIMEOUT_S + GRACE_S):
                    conn = await aiomysql.connect(
                        host=login.host,
                        port=login.port,
                        user=login.account,
                        password=login.password.get_secret_value(),
                        db=login.database,
                        connect_timeout=CONNECT_TIMEOUT_S,
                        init_command=f"SET query_timeout = {int(timeout_s)}",
                        autocommit=True,
                        charset="utf8mb4",
                    )
            except TimeoutError as exc:
                raise Unreadable(Why.UNREACHABLE) from exc
            except (pymysql.err.MySQLError, OSError) as exc:
                raise _translate(exc) from exc
            try:
                yield _Session(conn, timeout_s)
            finally:
                conn.close()


def _translate(exc: Exception) -> Unreadable:
    code = exc.args[0] if exc.args and isinstance(exc.args[0], int) else None
    if code in _DENIED:
        why = Why.DENIED
    elif code in _UNREACHABLE or not isinstance(exc, pymysql.err.MySQLError):
        why = Why.UNREACHABLE
    else:
        why = Why.REFUSED
    logger.warning("分析库没有答上来（%s）：%s", why, exc)
    return Unreadable(why)
