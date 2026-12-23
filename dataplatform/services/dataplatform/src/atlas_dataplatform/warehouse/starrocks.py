"""StarRocksWarehouse：四个接口的唯一实现，走 MySQL 协议连入口节点。

12-22 在 4.1.9 上逐条验证过的几件事：
★ 同一段日期不能同时有两个临时块（范围重叠会被拒）。所以开新块之前先丢掉这张表上别的临时块 ——
  上一次尝试要是还活着，它的块没了，写不进来，等于自动作废。
★ 临时块换上去之后就不存在了，「换过没有」看它在不在。
★ 同一个标签第二次提交会被拒，不会算两遍。
★ 只给视图权限的账号查得到视图，查不到底下的总表；库里新建的视图自动可读。
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from datetime import date
from decimal import Decimal
from uuid import UUID

from .client import WarehouseClient, literal
from .layout import TableLayout
from .model import (
    LoadState,
    LoadStatus,
    ReaderLimits,
    Slice,
    Staging,
    TableSpec,
    ViewSpec,
    WarehouseError,
    WarehouseErrorKind,
    WarehouseRole,
    Zone,
    identifier,
)
from .roles import READER_ROLE

__all__ = ["StarRocksWarehouse"]

logger = logging.getLogger(__name__)

#: 写入语句自己的上限（秒）。★ 不是任务的时长上限：卡住由执行器按「有没有进展」判断，这里只是不让
#: 一条没人要的语句永远挂着（StarRocks 必须给一个数，最多 3 天）
INSERT_TIMEOUT_S = 3 * 24 * 3600

_LOAD_STATES = {
    "FINISHED": LoadState.FINISHED,
    "CANCELLED": LoadState.CANCELLED,
}


class StarRocksWarehouse:
    def __init__(self, client: WarehouseClient) -> None:
        self._db = client

    async def aclose(self) -> None:
        await self._db.aclose()

    # ───────────────────────────── 建表、加列

    async def ensure(self, table: TableSpec) -> None:
        role = table.zone.owner
        await self._db.execute(role, TableLayout.create_sql(table))
        rows = await self._db.query(
            role,
            "SELECT COLUMN_NAME AS name FROM information_schema.columns "
            f"WHERE TABLE_SCHEMA = '{table.zone.value}' "
            f"AND TABLE_NAME = '{identifier(table.name)}'",
        )
        have = {r["name"] for r in rows}
        extra = [c for c in table.columns if c.name not in have]
        if not extra:
            return
        adds = ", ".join(
            f"ADD COLUMN `{identifier(c.name)}` {c.type} NULL COMMENT {literal(c.comment)}"
            for c in extra
        )
        try:
            await self._db.execute(role, f"ALTER TABLE {table.ref} {adds}")
        except WarehouseError:
            # 另一个执行器刚加过：再看一眼，还缺才算失败
            again = await self._db.query(role, f"DESC {table.ref}")
            if not {c.name for c in extra} <= {r["Field"] for r in again}:
                raise

    # ───────────────────────────── 临时块、日期块

    @staticmethod
    def _range(table: TableSpec, biz_date: date) -> str:
        start, end = table.bounds(biz_date)
        return f"VALUES [('{start.isoformat()}'), ('{end.isoformat()}'))"

    async def add_temp(self, staging: Staging) -> None:
        table = staging.table
        role = table.zone.owner
        span = self._range(table, staging.biz_date)
        stale = [n for n in await self.temps(table) if n != staging.name]
        await self.drop_temps(table, stale)
        await self._db.execute(
            role,
            f"ALTER TABLE {table.ref} ADD PARTITION IF NOT EXISTS "
            f"`{table.partition(staging.biz_date)}` {span}",
            f"ALTER TABLE {table.ref} ADD TEMPORARY PARTITION `{identifier(staging.name)}` {span}",
        )

    async def replace(self, staging: Staging) -> None:
        table = staging.table
        await self._db.execute(
            table.zone.owner,
            f"ALTER TABLE {table.ref} REPLACE PARTITION (`{table.partition(staging.biz_date)}`) "
            f"WITH TEMPORARY PARTITION (`{identifier(staging.name)}`)",
        )

    async def temps(self, table: TableSpec) -> list[str]:
        rows = await self._db.query(table.zone.owner, f"SHOW TEMPORARY PARTITIONS FROM {table.ref}")
        return [str(r["PartitionName"]) for r in rows]

    async def exists(self, staging: Staging) -> bool:
        return staging.name in await self.temps(staging.table)

    async def drop_temp(self, staging: Staging) -> None:
        await self.drop_temps(staging.table, [staging.name])

    async def drop_temps(self, table: TableSpec, names: Sequence[str]) -> None:
        if not names:
            return
        await self._db.execute(
            table.zone.owner,
            *(
                f"ALTER TABLE {table.ref} DROP TEMPORARY PARTITION IF EXISTS `{identifier(n)}`"
                for n in names
            ),
        )

    async def drop_dates(self, table: TableSpec, dates: Sequence[date]) -> None:
        if not dates:
            return
        await self._db.execute(
            table.zone.owner,
            *(
                f"ALTER TABLE {table.ref} DROP PARTITION IF EXISTS `{table.partition(d)}` FORCE"
                for d in dates
            ),
        )

    async def rows(self, piece: Slice) -> int:
        value = await self._db.scalar(piece.table.zone.owner, f"SELECT COUNT(*) FROM {piece.ref}")
        return int(value or 0)

    async def total(self, piece: Slice, column: str) -> Decimal:
        value = await self._db.scalar(
            piece.table.zone.owner,
            f"SELECT COALESCE(SUM(`{identifier(column)}`), 0) FROM {piece.ref}",
        )
        return Decimal(str(value or 0))

    async def missing(self, piece: Slice, columns: Sequence[str]) -> int:
        # 转成文本再比：日期、数字列和空串比会报类型不对
        empty = " OR ".join(
            f"`{identifier(c)}` IS NULL OR CAST(`{c}` AS STRING) = ''" for c in columns
        )
        value = await self._db.scalar(
            piece.table.zone.owner, f"SELECT COUNT(*) FROM {piece.ref} WHERE {empty}"
        )
        return int(value or 0)

    async def duplicates(self, piece: Slice, key: Sequence[str]) -> int:
        cols = ", ".join(f"`{identifier(c)}`" for c in key)
        value = await self._db.scalar(
            piece.table.zone.owner,
            f"SELECT COUNT(*) FROM (SELECT {cols} FROM {piece.ref} "
            f"GROUP BY {cols} HAVING COUNT(*) > 1) AS d",
        )
        return int(value or 0)

    # ───────────────────────────── 写入

    async def insert(self, staging: Staging, select: str, label: str) -> None:
        table = staging.table
        cols = ", ".join(f"`{c}`" for c in table.column_names)
        await self._db.execute(
            table.zone.owner,
            f"SET insert_timeout = {INSERT_TIMEOUT_S}",
            f"INSERT INTO {table.ref} TEMPORARY PARTITION (`{identifier(staging.name)}`) "
            f"WITH LABEL `{identifier(label)}` ({cols}) {select}",
        )

    async def copy(self, source: Slice, target: Staging, label: str) -> None:
        table = target.table
        day = f"DATE '{target.biz_date.isoformat()}'"
        cols = ", ".join(day if c == table.date_column else f"`{c}`" for c in table.column_names)
        await self.insert(target, f"SELECT {cols} FROM {source.ref}", label)

    async def upsert(
        self, table: str, columns: Sequence[str], rows: Sequence[Sequence[object]]
    ) -> None:
        if not rows:
            return
        cols = ", ".join(f"`{identifier(c)}`" for c in columns)
        values = ", ".join(
            "(" + ", ".join("NULL" if v is None else literal(str(v)) for v in row) + ")"
            for row in rows
        )
        await self._db.execute(
            WarehouseRole.TRANSFORM,
            f"INSERT INTO `{Zone.MODELED.value}`.`{identifier(table)}` ({cols}) VALUES {values}",
        )

    async def status(self, label: str) -> LoadStatus:
        rows = await self._db.query(
            WarehouseRole.TRANSFORM,
            "SELECT STATE, SCAN_ROWS, SINK_ROWS, ERROR_MSG FROM information_schema.loads "
            f"WHERE LABEL = {literal(label)}",
        )
        if not rows:
            return LoadStatus(LoadState.UNKNOWN)
        row = rows[0]
        return LoadStatus(
            _LOAD_STATES.get(str(row["STATE"]), LoadState.RUNNING),
            rows=int(row["SINK_ROWS"] or 0),
            scanned=int(row["SCAN_ROWS"] or 0),
            error=str(row["ERROR_MSG"] or ""),
        )

    async def kill(self, zone: Zone, label: str) -> None:
        """只看得到自己账号的连接，所以要用发它的那个账号。停不掉也不要紧：它写的临时块会被丢掉。"""
        rows = await self._db.query(zone.owner, "SHOW FULL PROCESSLIST")
        mine = [int(r["Id"]) for r in rows if f"`{label}`" in str(r.get("Info") or "")]
        # 逐个：同一个标签最多一条在跑
        for conn_id in mine:
            await self._db.execute(zone.owner, f"KILL QUERY {conn_id}")

    # ───────────────────────────── 企业的出口

    async def create_database(self, database: str) -> None:
        await self._db.execute(
            WarehouseRole.ADMIN, f"CREATE DATABASE IF NOT EXISTS `{identifier(database)}`"
        )

    async def drop_database(self, database: str) -> None:
        await self._db.execute(
            WarehouseRole.ADMIN, f"DROP DATABASE IF EXISTS `{identifier(database)}` FORCE"
        )

    async def replace_views(self, database: str, views: Sequence[ViewSpec]) -> None:
        db = identifier(database)
        rows = await self._db.query(
            WarehouseRole.ADMIN,
            f"SELECT TABLE_NAME AS name FROM information_schema.views WHERE TABLE_SCHEMA = '{db}'",
        )
        wanted = {v.name for v in views}
        statements = [_view_sql(db, v) for v in views]
        statements += [
            f"DROP VIEW IF EXISTS `{db}`.`{identifier(r['name'])}`"
            for r in rows
            if r["name"] not in wanted
        ]
        await self._db.execute(WarehouseRole.ADMIN, *statements)

    async def upsert_reader(
        self, account: str, password: str, database: str, limits: ReaderLimits
    ) -> None:
        who, db, pwd = identifier(account), identifier(database), literal(password)
        await self._db.execute(
            WarehouseRole.ADMIN,
            f"CREATE USER IF NOT EXISTS '{who}' IDENTIFIED BY {pwd}",
            f"ALTER USER '{who}' IDENTIFIED BY {pwd}",
            f"GRANT SELECT ON ALL VIEWS IN DATABASE `{db}` TO USER '{who}'",
            f"GRANT `{READER_ROLE}` TO USER '{who}'",
            f"SET DEFAULT ROLE `{READER_ROLE}` TO '{who}'",
            f"ALTER USER '{who}' SET PROPERTIES "
            f"('max_user_connections' = '{int(limits.max_connections)}')",
        )

    async def drop_reader(self, account: str) -> None:
        who = identifier(account)
        await self._db.execute(WarehouseRole.ADMIN, f"DROP USER IF EXISTS '{who}'")
        # 已经连着的也断开：账号删了，旧连接还能接着查
        rows = await self._db.query(WarehouseRole.ADMIN, "SHOW FULL PROCESSLIST")
        # 逐个：一个企业的连接数有上限（ReaderLimits）
        for conn_id in [int(r["Id"]) for r in rows if r.get("User") == who]:
            try:
                await self._db.execute(WarehouseRole.ADMIN, f"KILL {conn_id}")
            except WarehouseError as exc:
                if exc.kind is not WarehouseErrorKind.REJECTED:
                    raise  # 被拒绝 = 连接自己已经断了

    async def delete_tenant_rows(self, table: TableSpec, tenant_uuid: UUID) -> None:
        try:
            await self._db.execute(
                WarehouseRole.ADMIN, f"DELETE FROM {table.ref} WHERE tenant_uuid = '{tenant_uuid}'"
            )
        except WarehouseError as exc:
            # 表还没建过（一次都没同步）：没有行可删
            if exc.kind is WarehouseErrorKind.REJECTED and not await self._has(table):
                return
            raise

    async def _has(self, table: TableSpec) -> bool:
        found = await self._db.scalar(
            WarehouseRole.ADMIN,
            "SELECT COUNT(*) FROM information_schema.tables "
            f"WHERE TABLE_SCHEMA = '{table.zone.value}' "
            f"AND TABLE_NAME = '{identifier(table.name)}'",
        )
        return bool(found)


def _view_sql(database: str, view: ViewSpec) -> str:
    cols = ", ".join(f"`{identifier(c.name)}` COMMENT {literal(c.comment)}" for c in view.columns)
    return (
        f"CREATE OR REPLACE VIEW `{database}`.`{identifier(view.name)}` ({cols}) "
        f"COMMENT {literal(view.comment)} AS {view.select}"
    )
