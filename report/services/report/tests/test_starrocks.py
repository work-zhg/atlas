"""StarRocks 方言：发出去的语句和参数、读回来的结果怎么解释、报错怎么翻译。

不连 StarRocks：驱动（aiomysql）换成替身，语句由替身记下，结果和报错照真库（4.1）的样子写。
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import date
from typing import Any

import pymysql
import pytest
from atlas_report.connections import (
    ConnectionSpec,
    DbError,
    DbErrorKind,
    DbKind,
    SslMode,
    StarRocksDialect,
)
from atlas_report.connections.dialects import mysql

SPEC = ConnectionSpec(
    DbKind.STARROCKS, "sr.test", 9030, "dw", None, SslMode.DISABLE, "report_dialect_ro"
)

type Answer = list[tuple[Any, ...]] | Exception


class FakeDriver:
    """代替 aiomysql：按语句里的一段字回答；没登记的语句回空结果。"""

    def __init__(self) -> None:
        self.answers: dict[str, Answer] = {}
        self.sent: list[tuple[str, tuple[Any, ...]]] = []
        self.refuse: Exception | None = None

    async def connect(self, **_: Any) -> FakeDriver:
        if self.refuse is not None:
            raise self.refuse
        return self

    def close(self) -> None: ...

    # 连接和游标用同一个对象
    def cursor(self) -> FakeDriver:
        return self

    async def __aenter__(self) -> FakeDriver:
        return self

    async def __aexit__(self, *_: object) -> None: ...

    async def execute(self, sql: str, params: tuple[Any, ...]) -> None:
        self.sent.append((sql, params))
        # 长的先比：「SHOW GRANTS FOR ROLE …」里也有「SHOW GRANTS」
        parts = sorted((p for p in self.answers if p in sql), key=len, reverse=True)
        answer = self.answers[parts[0]] if parts else []
        if isinstance(answer, Exception):
            raise answer
        self._rows = answer
        self.description = [("c",)]

    async def fetchall(self) -> list[tuple[Any, ...]]:
        return self._rows


@pytest.fixture
def driver(monkeypatch: pytest.MonkeyPatch) -> FakeDriver:
    fake = FakeDriver()
    monkeypatch.setattr(mysql.aiomysql, "connect", fake.connect)
    return fake


async def _with_session(use: Callable[[StarRocksDialect, Any], Any]) -> Any:
    dialect = StarRocksDialect()
    async with await dialect.connect("127.0.0.1", SPEC, "ro-1", timeout=5) as s:
        return await use(dialect, s)


async def test_reads_version_comments_and_types(driver: FakeDriver) -> None:
    driver.answers = {
        "CURRENT_VERSION": [("4.1.9-6df1b41",)],
        "information_schema.tables": [("v_day", "日汇总", None)],
        "information_schema.columns": [("d", "date", "日期"), ("amount", "decimal(38,6)", None)],
    }
    assert await _with_session(lambda d, s: d.version(s)) == "StarRocks 4.1.9"
    (table,) = await _with_session(lambda d, s: d.tables(s, SPEC))
    assert (table.name, table.comment, table.rows) == ("v_day", "日汇总", None)
    cols = await _with_session(lambda d, s: d.columns(s, SPEC, "v_day"))
    assert [(c.name, c.db_type, c.comment) for c in cols] == [
        ("d", "date", "日期"),
        ("amount", "decimal(38,6)", ""),
    ]
    assert [params for _, params in driver.sent] == [(), ("dw",), ("dw", "v_day")]


@pytest.mark.parametrize(
    ("grants", "writable"),
    [
        ({"SHOW GRANTS": ["GRANT SELECT ON VIEW dw.v_day TO USER 'ro'@'%'"]}, False),
        ({"SHOW GRANTS": ["GRANT ALL ON *.* TO USER 'root'@'%'"]}, True),
        # 平台给报表账号的角色只用来分资源，里面没有权限，不能因此提醒「这个账号能写」
        (
            {
                "SHOW GRANTS": ["GRANT 'rd_outer' TO 'ro'@'%'"],
                "SHOW GRANTS FOR ROLE 'rd_outer'": [],
            },
            False,
        ),
        # 权限在角色套着的角色里
        (
            {
                "SHOW GRANTS": ["GRANT 'rd_outer' TO 'ro'@'%'"],
                "SHOW GRANTS FOR ROLE 'rd_outer'": ["GRANT 'rd_inner' TO ROLE 'rd_outer'"],
                "SHOW GRANTS FOR ROLE 'rd_inner'": [
                    "GRANT INSERT ON ALL TABLES IN DATABASE dw TO ROLE 'rd_inner'"
                ],
            },
            True,
        ),
        # 看不了的角色（内置的管理角色）当能写
        (
            {
                "SHOW GRANTS": ["GRANT 'db_admin' TO 'ro'@'%'"],
                "SHOW GRANTS FOR ROLE 'db_admin'": None,
            },
            True,
        ),
    ],
)
async def test_write_privileges_are_found_through_roles(
    driver: FakeDriver, grants: dict[str, list[str] | None], writable: bool
) -> None:
    denied = pymysql.err.OperationalError(5203, "Access denied; you need GRANT")
    driver.answers = {
        k: denied if rows is None else [("'ro'@'%'", None, r) for r in rows]
        for k, rows in grants.items()
    }
    assert await _with_session(lambda d, s: d.can_write(s, SPEC)) is writable


@pytest.mark.parametrize(
    ("grain", "expected"),
    [
        ("day", "DATE_FORMAT(`d`, '%Y-%m-%d')"),
        ("week", "DATE_FORMAT(DATE_TRUNC('week', `d`), '%Y-%m-%d')"),
        ("month", "DATE_FORMAT(`d`, '%Y-%m')"),
        ("quarter", "CONCAT(YEAR(`d`), '-Q', QUARTER(`d`))"),
        ("year", "DATE_FORMAT(`d`, '%Y')"),
    ],
)
def test_time_buckets(grain: str, expected: str) -> None:
    w = StarRocksDialect().writer()
    # 驱动填参数时把 %% 还原成 %
    assert w.time_bucket(w.quote("d"), grain) % () == expected


async def test_values_go_as_params(driver: FakeDriver) -> None:
    driver.answers = {"SELECT": [(0.5,)]}
    w = StarRocksDialect().writer()
    names = ["甲%", "x' OR '1'='1"]
    sql = (
        f"SELECT {w.to_float('SUM(amount)')} / SUM(n) FROM v_day "
        f"WHERE {w.in_values('name', names)} AND d >= {w.date_param(date(2026, 1, 1))}"
    )
    rows = await _with_session(lambda d, s: d.run(s, sql, w.params, timeout_s=30))
    assert rows.rows == [(0.5,)]
    assert driver.sent == [
        ("SET query_timeout = 30", ()),
        (
            "SELECT CAST(SUM(amount) AS DOUBLE) / SUM(n) FROM v_day "
            "WHERE name IN (%s, %s) AND d >= CAST(%s AS DATE)",
            (*names, date(2026, 1, 1)),
        ),
    ]


@pytest.mark.parametrize(
    ("message", "kind", "column"),
    [
        ("Getting analyzing error. Detail message: Column 'nope' cannot be resolved.",
         DbErrorKind.MISSING_COLUMN, "nope"),
        ("Getting analyzing error. Detail message: Unknown table 'dw.v_gone'.",
         DbErrorKind.MISSING_TABLE, None),
        ("Query reached its timeout of 1 seconds, please increase the 'query_timeout'",
         DbErrorKind.TIMEOUT, None),
    ],
)  # fmt: skip
async def test_query_errors(
    driver: FakeDriver, message: str, kind: DbErrorKind, column: str | None
) -> None:
    driver.answers = {"SELECT": pymysql.err.ProgrammingError(1064, message)}
    with pytest.raises(DbError) as failed:
        await _with_session(lambda d, s: d.run(s, "SELECT 1 FROM v_day", [], timeout_s=1))
    assert (failed.value.kind, failed.value.column) == (kind, column)


@pytest.mark.parametrize(
    ("error", "kind"),
    [
        (pymysql.err.OperationalError(1045, "Access denied for user"), DbErrorKind.AUTH_FAILED),
        (pymysql.err.OperationalError(1064, "Unknown database 'x'"), DbErrorKind.NO_DATABASE),
        (pymysql.err.OperationalError(2003, "Can't connect"), DbErrorKind.UNREACHABLE),
    ],
)
async def test_connect_errors(driver: FakeDriver, error: Exception, kind: DbErrorKind) -> None:
    driver.refuse = error
    with pytest.raises(DbError) as refused:
        await _with_session(lambda d, s: d.version(s))
    assert refused.value.kind is kind
