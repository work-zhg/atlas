from __future__ import annotations

import socket
from collections.abc import Callable
from dataclasses import replace
from datetime import date
from decimal import Decimal
from typing import Any
from uuid import UUID

import pymysql
import pytest
from atlas_dataplatform.execution.executor import failure_of
from atlas_dataplatform.warehouse import (
    ColumnSpec,
    FixedAccounts,
    LoadState,
    ReaderAccount,
    ReaderRole,
    Slice,
    Span,
    Staging,
    StarRocksWarehouse,
    TableSpec,
    ViewSpec,
    WarehouseAccount,
    WarehouseError,
    WarehouseErrorKind,
    WarehouseRole,
    Zone,
)
from atlas_dataplatform.warehouse import client as client_module
from atlas_dataplatform.warehouse.client import WarehouseClient, translate
from atlas_dataplatform.warehouse.roles import ResourceGroups, ViewReaders, bootstrap, join_nodes

A = UUID("0193aaaa-0000-7000-8000-000000000001")
D = date(2026, 12, 22)
CALLS = TableSpec(
    zone=Zone.MODELED,
    name="t_calls",
    comment="调用（测试）",
    date_column="biz_date",
    columns=(
        ColumnSpec("biz_date", "DATE", "业务日期"),
        ColumnSpec("tenant_uuid", "VARCHAR(36)", "企业编号"),
        ColumnSpec("call_uuid", "VARCHAR(36)", "调用编号"),
        ColumnSpec("cost", "DECIMAL(38,6)", "费用（元）"),
    ),
)
T = "`dw`.`t_calls`"
S1 = Staging(CALLS, D, "tp_a1")
TEMP = f"{T} TEMPORARY PARTITION (`tp_a1`)"

type Rows = list[dict[str, Any]]
type Answer = Rows | Exception | Callable[[], Rows]


class FakeStarRocks:
    def __init__(self) -> None:
        self.passwords: dict[str, str] | None = None
        self.answers: dict[str, Answer] = {}
        self.sent: list[tuple[str, str]] = []
        self.pools: list[str] = []

    async def create_pool(self, **kw: Any) -> _Pool:
        self.pools.append(kw["user"])
        return _Pool(self, kw["user"], kw["password"])

    def statements(self, account: str | None = None) -> list[str]:
        return [sql for who, sql in self.sent if account in (None, who)]


class _Pool:
    def __init__(self, db: FakeStarRocks, account: str, password: str) -> None:
        self._db, self._account, self._password = db, account, password
        self._rows: Rows = []

    async def acquire(self) -> _Pool:
        known = self._db.passwords
        if known is not None and known.get(self._account) != self._password:
            raise pymysql.err.OperationalError(1045, "Access denied for user")
        return self

    def release(self, _conn: _Pool) -> None: ...

    def terminate(self) -> None: ...

    async def wait_closed(self) -> None: ...

    def cursor(self, _kind: Any = None) -> _Pool:
        return self

    async def __aenter__(self) -> _Pool:
        return self

    async def __aexit__(self, *_: object) -> None: ...

    async def execute(self, sql: str) -> None:
        self._db.sent.append((self._account, sql))
        found = next((a for part, a in self._db.answers.items() if part in sql), [])
        if isinstance(found, Exception):
            raise found
        self._rows = found() if callable(found) else found

    async def fetchall(self) -> Rows:
        return self._rows


@pytest.fixture
def db(monkeypatch: pytest.MonkeyPatch) -> FakeStarRocks:
    fake = FakeStarRocks()
    monkeypatch.setattr(client_module.aiomysql, "create_pool", fake.create_pool)
    return fake


@pytest.fixture
def client(db: FakeStarRocks) -> WarehouseClient:
    return WarehouseClient(
        "sr.test",
        9030,
        FixedAccounts({r: WarehouseAccount(f"dp_{r}", "pw") for r in WarehouseRole}),
    )


@pytest.fixture
def warehouse(client: WarehouseClient) -> StarRocksWarehouse:
    return StarRocksWarehouse(client)


def _columns(*names: str) -> Rows:
    return [{"name": n} for n in names]


REJECTED = pymysql.err.ProgrammingError(1064, "Getting analyzing error")


async def test_creates_the_table_sorted_by_tenant(
    db: FakeStarRocks, warehouse: StarRocksWarehouse
) -> None:
    db.answers = {"information_schema.columns": _columns(*CALLS.column_names)}
    await warehouse.ensure(CALLS)
    create = db.statements("dp_transform")[0]
    assert create == (
        f"CREATE TABLE IF NOT EXISTS {T} ("
        "`tenant_uuid` VARCHAR(36) NULL COMMENT '企业编号', "
        "`biz_date` DATE NOT NULL COMMENT '业务日期', "
        "`call_uuid` VARCHAR(36) NULL COMMENT '调用编号', "
        "`cost` DECIMAL(38,6) NULL COMMENT '费用（元）') "
        "DUPLICATE KEY(`tenant_uuid`) COMMENT '调用（测试）' "
        "PARTITION BY RANGE(`biz_date`) () DISTRIBUTED BY RANDOM"
    )
    assert not any(s.startswith("ALTER") for s in db.statements()), "列都在，不用动"


async def test_ensure_adds_new_columns(db: FakeStarRocks, warehouse: StarRocksWarehouse) -> None:
    db.answers = {"information_schema.columns": _columns(*CALLS.column_names)}
    wider = replace(CALLS, columns=(*CALLS.columns, ColumnSpec("model", "STRING", "模型")))
    await warehouse.ensure(wider)
    add = f"ALTER TABLE {T} ADD COLUMN `model` STRING NULL COMMENT '模型'"
    assert db.statements()[-1] == add

    db.answers |= {"ADD COLUMN": REJECTED, "DESC": [{"Field": c.name} for c in wider.columns]}
    await warehouse.ensure(wider)
    db.answers["DESC"] = [{"Field": c.name} for c in CALLS.columns]
    with pytest.raises(WarehouseError):
        await warehouse.ensure(wider)


async def test_freshness_table_gets_the_new_columns(
    db: FakeStarRocks, warehouse: StarRocksWarehouse
) -> None:
    old = ("table_name", "table_title", "biz_date", "released_at")
    db.answers = {"information_schema.columns": _columns(*old)}
    await warehouse.ensure_freshness()
    create, _, alter = db.statements("dp_transform")
    assert "PRIMARY KEY(`table_name`)" in create
    assert alter == (
        "ALTER TABLE `dw`.`data_freshness` "
        "ADD COLUMN `data_until` DATETIME NULL COMMENT '数据截至，业务时区', "
        "ADD COLUMN `settled` BOOLEAN NULL COMMENT '是否对过账'"
    )


async def test_new_staging_drops_the_older_attempts(
    db: FakeStarRocks, warehouse: StarRocksWarehouse
) -> None:
    db.answers = {"SHOW TEMPORARY PARTITIONS": [{"PartitionName": "tp_a0"}]}
    await warehouse.add_temp(S1)
    span = "VALUES [('2026-12-22'), ('2026-12-23'))"
    assert db.statements("dp_transform") == [
        f"SHOW TEMPORARY PARTITIONS FROM {T}",
        f"ALTER TABLE {T} DROP TEMPORARY PARTITION IF EXISTS `tp_a0`",
        f"ALTER TABLE {T} ADD PARTITION IF NOT EXISTS `p20261222` {span}",
        f"ALTER TABLE {T} ADD TEMPORARY PARTITION `tp_a1` {span}",
    ]


async def test_swap_and_drop(db: FakeStarRocks, warehouse: StarRocksWarehouse) -> None:
    await warehouse.replace(S1)
    await warehouse.drop_temp(S1)
    await warehouse.drop_dates(CALLS, [D, date(2026, 12, 21)])
    await warehouse.drop_dates(CALLS, [])
    assert db.statements("dp_transform") == [
        f"ALTER TABLE {T} REPLACE PARTITION (`p20261222`) WITH TEMPORARY PARTITION (`tp_a1`)",
        f"ALTER TABLE {T} DROP TEMPORARY PARTITION IF EXISTS `tp_a1`",
        f"ALTER TABLE {T} DROP PARTITION IF EXISTS `p20261222` FORCE",
        f"ALTER TABLE {T} DROP PARTITION IF EXISTS `p20261221` FORCE",
    ]


async def test_swapped_means_the_staging_is_gone(
    db: FakeStarRocks, warehouse: StarRocksWarehouse
) -> None:
    db.answers = {"SHOW TEMPORARY PARTITIONS": [{"PartitionName": "tp_a1"}]}
    assert await warehouse.exists(S1)
    db.answers = {}
    assert not await warehouse.exists(S1)


async def test_whole_table_is_one_partition(
    db: FakeStarRocks, warehouse: StarRocksWarehouse
) -> None:
    seen = replace(CALLS, name="t_seen", span=Span.WHOLE)
    s = Staging(seen, D, "tp_all")
    await warehouse.ensure(seen)
    await warehouse.add_temp(s)
    await warehouse.replace(s)
    sent = db.statements()
    assert "(PARTITION `p_all` VALUES [('0001-01-01'), ('9999-12-31')))" in sent[0]
    assert sent[-1].endswith("REPLACE PARTITION (`p_all`) WITH TEMPORARY PARTITION (`tp_all`)")


async def test_checks_look_at_one_piece(db: FakeStarRocks, warehouse: StarRocksWarehouse) -> None:
    db.answers = {"SELECT": [{"n": "3"}]}
    assert await warehouse.rows(S1.slice) == 3
    assert await warehouse.rows(Slice(CALLS, D)) == 3
    assert await warehouse.total(S1.slice, "cost") == Decimal(3)
    assert await warehouse.missing(S1.slice, ["tenant_uuid", "biz_date"]) == 3
    assert await warehouse.duplicates(S1.slice, ["tenant_uuid", "call_uuid"]) == 3
    assert db.statements("dp_transform") == [
        f"SELECT COUNT(*) FROM {TEMP}",
        f"SELECT COUNT(*) FROM {T} PARTITION (`p20261222`)",
        f"SELECT COALESCE(SUM(`cost`), 0) FROM {TEMP}",
        f"SELECT COUNT(*) FROM {TEMP} WHERE "
        "`tenant_uuid` IS NULL OR CAST(`tenant_uuid` AS STRING) = '' OR "
        "`biz_date` IS NULL OR CAST(`biz_date` AS STRING) = ''",
        f"SELECT COUNT(*) FROM (SELECT `tenant_uuid`, `call_uuid` FROM {TEMP} "
        "GROUP BY `tenant_uuid`, `call_uuid` HAVING COUNT(*) > 1) AS d",
    ]


async def test_writes_carry_the_label(db: FakeStarRocks, warehouse: StarRocksWarehouse) -> None:
    cols = "`biz_date`, `tenant_uuid`, `call_uuid`, `cost`"
    await warehouse.insert(S1, "SELECT 1", "run_a1")
    assert db.statements("dp_transform") == [
        "SET insert_timeout = 259200",
        f"INSERT INTO {TEMP} WITH LABEL `run_a1` ({cols}) SELECT 1",
    ]
    await warehouse.copy(Slice(CALLS, date(2026, 12, 20)), S1, "run_a2")
    assert db.statements()[-1] == (
        f"INSERT INTO {TEMP} WITH LABEL `run_a2` ({cols}) SELECT DATE '2026-12-22', "
        f"`tenant_uuid`, `call_uuid`, `cost` FROM {T} PARTITION (`p20261220`)"
    )


async def test_same_label_is_refused(db: FakeStarRocks, warehouse: StarRocksWarehouse) -> None:
    db.answers = {"INSERT": pymysql.err.DatabaseError(1064, "Label [run_a1] has already been used")}
    with pytest.raises(WarehouseError) as again:
        await warehouse.insert(S1, "SELECT 1", "run_a1")
    assert again.value.kind is WarehouseErrorKind.REJECTED


@pytest.mark.parametrize(
    ("state", "expected"),
    [
        ("FINISHED", LoadState.FINISHED),
        ("CANCELLED", LoadState.CANCELLED),
        ("LOADING", LoadState.RUNNING),
        (None, LoadState.UNKNOWN),
    ],
)
async def test_load_status(
    db: FakeStarRocks, warehouse: StarRocksWarehouse, state: str | None, expected: LoadState
) -> None:
    row = {"STATE": state, "SCAN_ROWS": 9, "SINK_ROWS": 2, "ERROR_MSG": None}
    db.answers = {"information_schema.loads WHERE LABEL = 'run_a1'": [row] if state else []}
    status = await warehouse.status("run_a1")
    assert status.state is expected
    assert (status.rows, status.scanned) == ((2, 9) if state else (0, 0))


async def test_kill_only_stops_that_label(db: FakeStarRocks, warehouse: StarRocksWarehouse) -> None:
    db.answers = {
        "SHOW FULL PROCESSLIST": [
            {"Id": 7, "Info": "INSERT … WITH LABEL `run_a1` (…)"},
            {"Id": 8, "Info": "INSERT … WITH LABEL `run_a11` (…)"},
            {"Id": 9, "Info": None},
        ]
    }
    await warehouse.kill(Zone.RAW, "run_a1")
    assert db.statements("dp_sync") == ["SHOW FULL PROCESSLIST", "KILL QUERY 7"]


async def test_upsert_escapes_values(db: FakeStarRocks, warehouse: StarRocksWarehouse) -> None:
    await warehouse.upsert("data_freshness", ["table_name", "biz_date"], [["a'b", None]])
    await warehouse.upsert("data_freshness", ["table_name"], [])
    assert db.statements() == [
        "INSERT INTO `dw`.`data_freshness` (`table_name`, `biz_date`) VALUES ('a\\'b', NULL)"
    ]


async def test_readers_only_see_the_two_view_databases(
    db: FakeStarRocks, client: WarehouseClient
) -> None:
    readers = ViewReaders(client, ["tenant_views", "platform_views"])
    report = ReaderAccount(ReaderRole.REPORT, "p'w", 5)
    await readers.ensure([report])
    assert db.statements("dp_admin") == [
        "CREATE DATABASE IF NOT EXISTS `tenant_views`",
        "CREATE DATABASE IF NOT EXISTS `platform_views`",
        "CREATE USER IF NOT EXISTS 'view_report' IDENTIFIED BY 'p\\'w'",
        "ALTER USER 'view_report' IDENTIFIED BY 'p\\'w'",
        "GRANT SELECT ON ALL VIEWS IN DATABASE `tenant_views` TO USER 'view_report'",
        "GRANT SELECT ON ALL VIEWS IN DATABASE `platform_views` TO USER 'view_report'",
        "GRANT `report_reader` TO USER 'view_report'",
        "SET DEFAULT ROLE `report_reader` TO 'view_report'",
        "ALTER USER 'view_report' SET PROPERTIES ('max_user_connections' = '5')",
    ]
    db.sent.clear()
    alert = ReaderAccount(ReaderRole.ALERT, "pw", 2)
    await readers.ensure([report, alert])
    said = db.statements("dp_admin")
    assert "SET DEFAULT ROLE `alert_reader` TO 'view_alert'" in said
    assert not any("view_report" in s or "report_reader" in s for s in said), "没改过的不重设"
    assert "pw" not in repr(alert)


async def test_rows_of_a_closed_tenant_are_absorbed_once(
    db: FakeStarRocks, warehouse: StarRocksWarehouse
) -> None:
    db.answers = {"information_schema.loads": [], "information_schema.tables": [{"n": 1}]}
    await warehouse.absorb(CALLS, A, {"tenant_uuid": "0"}, "closed_1")
    (said,) = [s for s in db.statements() if s.startswith("INSERT")]
    assert "WITH LABEL `closed_1`" in said
    assert ") SELECT `biz_date`, '0', `call_uuid`, `cost` FROM" in said
    assert said.endswith(f"FROM {T} WHERE `tenant_uuid` = '{A}'")
    db.sent.clear()
    db.answers["information_schema.loads"] = [
        {"STATE": "FINISHED", "SINK_ROWS": 1, "SCAN_ROWS": 1, "ERROR_MSG": None}
    ]
    await warehouse.absorb(CALLS, A, {"tenant_uuid": "0"}, "closed_1")
    assert not any(s.startswith("INSERT") for s in db.statements()), "做过一次就不再并"


async def test_a_missing_view_has_no_rows(db: FakeStarRocks, warehouse: StarRocksWarehouse) -> None:
    db.answers = {"information_schema.columns": [{"n": 1}]}
    assert await warehouse.view_rows("tenant_views", "view_catalog", ["view_name", "version"]) == []
    db.answers = {
        "information_schema.columns": [{"n": 2}],
        "`tenant_views`.`view_catalog`": [{"view_name": "a", "version": "1"}],
    }
    found = await warehouse.view_rows("tenant_views", "view_catalog", ["view_name", "version"])
    assert found == [("a", "1")]


async def test_views_are_replaced_as_a_set(
    db: FakeStarRocks, warehouse: StarRocksWarehouse
) -> None:
    db.answers = {"information_schema.views": _columns("calls", "old")}
    select = f"SELECT `cost` FROM {T} WHERE `tenant_uuid` = '{A}'"
    await warehouse.replace_views("mart_a", [ViewSpec("calls", "调用", CALLS.columns[3:], select)])
    assert db.statements("dp_admin")[1:] == [
        "CREATE OR REPLACE VIEW `mart_a`.`calls` (`cost` COMMENT '费用（元）') "
        f"COMMENT '调用' AS {select}",
        "DROP VIEW IF EXISTS `mart_a`.`old`",
    ]


async def test_dropped_reader_is_cut_off(db: FakeStarRocks, warehouse: StarRocksWarehouse) -> None:
    db.answers = {
        "SHOW FULL PROCESSLIST": [{"Id": 1, "User": "rpt_a"}, {"Id": 2, "User": "rpt_b"}],
        "KILL": pymysql.err.OperationalError(1094, "Unknown thread id"),
    }
    await warehouse.drop_reader("rpt_a")
    await warehouse.drop_database("mart_a")
    assert db.statements("dp_admin") == [
        "DROP USER IF EXISTS 'rpt_a'",
        "SHOW FULL PROCESSLIST",
        "KILL 1",
        "DROP DATABASE IF EXISTS `mart_a` FORCE",
    ]


async def test_delete_tenant_rows(db: FakeStarRocks, warehouse: StarRocksWarehouse) -> None:
    await warehouse.delete_tenant_rows(CALLS, A)
    assert db.sent == [("dp_admin", f"DELETE FROM {T} WHERE tenant_uuid = '{A}'")]
    db.answers = {"DELETE": REJECTED, "information_schema.tables": [{"n": 0}]}
    await warehouse.delete_tenant_rows(CALLS, A)
    db.answers["information_schema.tables"] = [{"n": 1}]
    with pytest.raises(WarehouseError):
        await warehouse.delete_tenant_rows(CALLS, A)


def test_odd_identifiers_never_reach_a_statement() -> None:
    with pytest.raises(ValueError, match="不合规的标识符"):
        _ = replace(CALLS, name="x`; DROP TABLE y").ref


async def test_bootstrap_gives_each_role_its_own_zone(db: FakeStarRocks) -> None:
    accounts = await bootstrap("sr.test", 9030, "root-pw")
    assert {who for who, _ in db.sent} == {"root"}
    grants = {
        role: [s for s in db.statements() if s.startswith("GRANT") and f"'{who.account}'" in s]
        for role, who in accounts.items()
    }
    assert grants[WarehouseRole.SYNC] == [
        "GRANT CREATE TABLE ON DATABASE `ods` TO USER 'dp_sync'",
        "GRANT ALL ON ALL TABLES IN DATABASE `ods` TO USER 'dp_sync'",
    ]
    assert grants[WarehouseRole.TRANSFORM] == [
        "GRANT CREATE TABLE ON DATABASE `dw` TO USER 'dp_transform'",
        "GRANT ALL ON ALL TABLES IN DATABASE `dw` TO USER 'dp_transform'",
        "GRANT SELECT ON ALL TABLES IN DATABASE `ods` TO USER 'dp_transform'",
    ]
    assert not any("report_reader" in s for s in db.statements() if s.startswith("GRANT"))
    assert len({who.password for who in accounts.values()}) == 3


async def test_files_are_blacklisted_once(db: FakeStarRocks) -> None:
    await bootstrap("sr.test", 9030, "root-pw")
    (rule,) = [s for s in db.statements() if s.startswith("ADD SQLBLACKLIST")]
    assert "files" in rule
    db.sent.clear()
    db.answers = {"SHOW SQLBLACKLIST": [{"Id": 1, "Pattern": r"(?is).*\bfiles\b.*"}]}
    await bootstrap("sr.test", 9030, "root-pw")
    assert not any(s.startswith("ADD SQLBLACKLIST") for s in db.statements())


async def test_fresh_install_has_no_root_password(db: FakeStarRocks) -> None:
    db.passwords = {"root": ""}

    def ready() -> Rows:
        return [{"n": 1}]

    def change() -> Rows:
        db.passwords = {"root": "root-pw"}
        return []

    db.answers = {
        "ALTER USER 'root' IDENTIFIED BY 'root-pw'": change,
        "SHOW COMPUTE NODES": [{"IP": "cn-0", "HeartbeatPort": 9050}],
        "be_configs": ready,
    }
    assert await join_nodes("sr.test", 9030, "root-pw", ["cn-0:9050", "cn-1:9050"]) == ["cn-1:9050"]
    assert "ALTER SYSTEM ADD COMPUTE NODE 'cn-1:9050'" in db.statements()


async def test_report_queries_outweigh_the_pipeline(
    db: FakeStarRocks, client: WarehouseClient
) -> None:
    groups = ResourceGroups(client)
    for cores, weight in ((0, 100), (1, 0)):
        db.sent.clear()
        await groups.ensure(
            report_cores=cores,
            pipeline_percent=25,
            alert_percent=10,
            query_mem_mb=512,
            query_cpu_s=30,
        )
        report = next(
            s for s in db.statements() if s.startswith("ALTER RESOURCE GROUP `rg_report`")
        )
        assert f"'cpu_weight_percent' = '{weight}', 'exclusive_cpu_cores' = '{cores}'" in report
        assert "'big_query_mem_limit' = '536870912'" in report
        assert "'big_query_cpu_second_limit' = '30'" in report
        pipeline = "ALTER RESOURCE GROUP `rg_pipeline` WITH ('cpu_weight_percent' = '25')"
        assert pipeline in db.statements()
        alert = next(s for s in db.statements() if s.startswith("ALTER RESOURCE GROUP `rg_alert`"))
        assert "'cpu_weight_percent' = '10', 'big_query_mem_limit' = '536870912'" in alert


@pytest.mark.parametrize(
    ("error", "kind"),
    [
        (pymysql.err.OperationalError(5203, "Access denied"), WarehouseErrorKind.AUTH),
        (pymysql.err.OperationalError(2013, "Lost connection"), WarehouseErrorKind.UNREACHABLE),
        (OSError("refused"), WarehouseErrorKind.UNREACHABLE),
        (REJECTED, WarehouseErrorKind.REJECTED),
    ],
)
async def test_errors_are_sorted(
    db: FakeStarRocks, client: WarehouseClient, error: Exception, kind: WarehouseErrorKind
) -> None:
    db.answers = {"SELECT": error}
    with pytest.raises(WarehouseError) as failed:
        await client.query(WarehouseRole.SYNC, "SELECT 1")
    assert failed.value.kind is kind


async def test_changed_password_rebuilds_the_pool(
    db: FakeStarRocks, client: WarehouseClient
) -> None:
    await client.query(WarehouseRole.SYNC, "SELECT 1")
    await client.query(WarehouseRole.SYNC, "SELECT 1")
    assert db.pools == ["dp_sync"], "一个角色一个池子"
    db.passwords = {"dp_sync": "new"}
    with pytest.raises(WarehouseError) as denied:
        await client.query(WarehouseRole.SYNC, "SELECT 1")
    assert denied.value.kind is WarehouseErrorKind.AUTH
    db.passwords = {"dp_sync": "pw"}
    await client.query(WarehouseRole.SYNC, "SELECT 1")
    assert db.pools == ["dp_sync", "dp_sync"]


def _raised(code: int, text: str, cause: Exception | None) -> Exception:
    exc = pymysql.err.OperationalError(code, text)
    exc.__cause__ = cause
    return exc


@pytest.mark.parametrize(
    ("exc", "said"),
    [
        (
            _raised(2003, "Can't connect to MySQL server on 'db'", socket.gaierror(-2, "unknown")),
            "地址解析失败",
        ),
        (_raised(2003, "Can't connect", ConnectionRefusedError(111, "refused")), "连接被拒绝"),
        (_raised(2013, "Lost connection to MySQL server during query", None), "连接中断"),
        (socket.gaierror(-2, "Name or service not known"), "地址解析失败"),
        (TimeoutError(), "连接超时"),
    ],
)
def test_lost_connection_is_told_in_words(exc: Exception, said: str) -> None:
    error = translate(exc)
    assert (error.kind, error.message) == (
        WarehouseErrorKind.UNREACHABLE,
        f"分析库连接失败：{said}",
    )


def test_unexpected_errors_do_not_show_the_raw_text() -> None:
    assert failure_of(OSError(5, "Input/output error")).message == "任务执行中断：网络异常"
    assert failure_of(KeyError("rows")).message == (
        "任务执行异常（KeyError），详细原因请查看服务日志"
    )
