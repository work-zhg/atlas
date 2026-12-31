from __future__ import annotations

import asyncio
import logging
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Any, Final, Protocol

import aiomysql
import pymysql
from pydantic import SecretStr
from pymysql.constants import FIELD_TYPE

from .errors import SqlRefused, ViewsUnreadable, Why
from .i18n import t
from .model import ColumnType, Limits

__all__ = ["Address", "Rows", "StarRocksReader", "ViewReader"]

logger = logging.getLogger(__name__)

CONNECT_TIMEOUT_S = 5
GRACE_S = 3

_DENIED: Final = frozenset({1044, 1045, 1142, 1143, 1227, 5203})
_UNREACHABLE: Final = frozenset({2003, 2005, 2006, 2013, 2014, 2055})
_SLOW = re.compile(r"time ?out|timed? out|exceeded.*time limit|cancelled", re.IGNORECASE)
_BIG = re.compile(r"mem(ory)?.*(limit|exceed)|big query|scan_rows|cpu_second", re.IGNORECASE)
_DETAIL = re.compile(r"Detail message:\s*(.+?)\.?\s*\Z", re.IGNORECASE | re.DOTALL)

_NUMBERS: Final = frozenset(
    {
        FIELD_TYPE.DECIMAL,
        FIELD_TYPE.TINY,
        FIELD_TYPE.SHORT,
        FIELD_TYPE.LONG,
        FIELD_TYPE.FLOAT,
        FIELD_TYPE.DOUBLE,
        FIELD_TYPE.LONGLONG,
        FIELD_TYPE.INT24,
        FIELD_TYPE.NEWDECIMAL,
    }
)
_DATES: Final = frozenset({FIELD_TYPE.DATE, FIELD_TYPE.NEWDATE})
_TIMES: Final = frozenset({FIELD_TYPE.DATETIME, FIELD_TYPE.TIMESTAMP})


@dataclass(frozen=True)
class Address:
    host: str
    port: int
    account: str
    password: SecretStr = field(repr=False)


@dataclass(frozen=True)
class Rows:
    columns: Sequence[tuple[str, ColumnType]]
    rows: Sequence[tuple[Any, ...]]


class ViewReader(Protocol):
    async def rows(self, text: str, limits: Limits) -> Rows: ...


class StarRocksReader:
    def __init__(self, address: Callable[[], Address]) -> None:
        self._address = address

    async def rows(self, text: str, limits: Limits) -> Rows:
        conn = await self._connect(limits)
        try:
            async with (
                asyncio.timeout(limits.seconds + GRACE_S),
                conn.cursor(aiomysql.SSCursor) as cur,
            ):
                await cur.execute(text)
                described = cur.description or ()
                found = await cur.fetchmany(limits.rows)
            return Rows([(d[0], _type(d[1])) for d in described], [tuple(r) for r in found])
        except TimeoutError as exc:
            raise ViewsUnreadable(Why.TIMEOUT) from exc
        except (pymysql.err.MySQLError, OSError) as exc:
            raise _translate(exc) from exc
        finally:
            conn.close()

    async def _connect(self, limits: Limits) -> aiomysql.Connection:
        address = self._address()
        if not address.host:
            raise ViewsUnreadable(Why.UNREACHABLE)
        try:
            async with asyncio.timeout(CONNECT_TIMEOUT_S + GRACE_S):
                return await aiomysql.connect(
                    host=address.host,
                    port=address.port,
                    user=address.account,
                    password=address.password.get_secret_value(),
                    connect_timeout=CONNECT_TIMEOUT_S,
                    init_command=(
                        f"SET query_timeout = {int(limits.seconds)}, "
                        f"sql_select_limit = {int(limits.rows)}, "
                        "sql_mode = 'ONLY_FULL_GROUP_BY'"
                    ),
                    autocommit=True,
                    charset="utf8mb4",
                )
        except TimeoutError as exc:
            raise ViewsUnreadable(Why.UNREACHABLE) from exc
        except (pymysql.err.MySQLError, OSError) as exc:
            raise _translate(exc) from exc


def _type(code: int) -> ColumnType:
    if code in _NUMBERS:
        return ColumnType.NUMBER
    if code in _DATES:
        return ColumnType.DATE
    return ColumnType.TIME if code in _TIMES else ColumnType.TEXT


def _translate(exc: Exception) -> ViewsUnreadable | SqlRefused:
    code = exc.args[0] if exc.args and isinstance(exc.args[0], int) else None
    said = str(exc.args[1]) if len(exc.args) > 1 else str(exc)
    if code in _DENIED:
        why = Why.DENIED
    elif code in _UNREACHABLE or not isinstance(exc, pymysql.err.MySQLError):
        why = Why.UNREACHABLE
    elif _BIG.search(said):
        why = Why.TOO_BIG
    elif _SLOW.search(said):
        why = Why.TIMEOUT
    else:
        detail = _DETAIL.search(said)
        return SqlRefused(t("sql.database", reason=(detail[1] if detail else said)[:300]))
    logger.warning("分析库没有答上来（%s）：%s", why, exc)
    return ViewsUnreadable(why)
