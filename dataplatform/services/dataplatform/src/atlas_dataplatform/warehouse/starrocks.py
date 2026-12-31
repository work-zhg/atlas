from __future__ import annotations

import logging
from collections.abc import Mapping, Sequence
from datetime import date
from decimal import Decimal
from uuid import UUID

from .client import WarehouseClient, literal
from .layout import FRESHNESS_COLUMNS, FRESHNESS_TABLE, TableLayout
from .model import (
    ColumnSpec,
    LoadState,
    LoadStatus,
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

__all__ = ["StarRocksWarehouse"]

logger = logging.getLogger(__name__)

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

    async def ensure(self, table: TableSpec) -> None:
        await self._build(table.zone, table.name, TableLayout.create_sql(table), table.columns)

    async def ensure_freshness(self) -> None:
        await self._build(
            Zone.MODELED, FRESHNESS_TABLE, TableLayout.freshness_sql(), FRESHNESS_COLUMNS
        )

    async def _build(
        self, zone: Zone, name: str, create_sql: str, columns: Sequence[ColumnSpec]
    ) -> None:
        role, ref = zone.owner, f"`{zone.value}`.`{identifier(name)}`"
        await self._db.execute(role, create_sql)
        rows = await self._db.query(
            role,
            "SELECT COLUMN_NAME AS name FROM information_schema.columns "
            f"WHERE TABLE_SCHEMA = '{zone.value}' AND TABLE_NAME = '{identifier(name)}'",
        )
        have = {r["name"] for r in rows}
        extra = [c for c in columns if c.name not in have]
        if not extra:
            return
        adds = ", ".join(
            f"ADD COLUMN `{identifier(c.name)}` {c.type} NULL COMMENT {literal(c.comment)}"
            for c in extra
        )
        try:
            await self._db.execute(role, f"ALTER TABLE {ref} {adds}")
        except WarehouseError:
            again = await self._db.query(role, f"DESC {ref}")
            if not {c.name for c in extra} <= {r["Field"] for r in again}:
                raise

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

    async def totals(self, piece: Slice, column: str, by: str) -> dict[str, Decimal]:
        rows = await self._db.query(
            piece.table.zone.owner,
            f"SELECT `{identifier(by)}` AS k, COALESCE(SUM(`{identifier(column)}`), 0) AS v "
            f"FROM {piece.ref} GROUP BY `{by}`",
        )
        return {str(r["k"]): Decimal(str(r["v"])) for r in rows}

    async def missing(self, piece: Slice, columns: Sequence[str]) -> int:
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
        rows = await self._db.query(zone.owner, "SHOW FULL PROCESSLIST")
        mine = [int(r["Id"]) for r in rows if f"`{label}`" in str(r.get("Info") or "")]
        # 逐个：同一个标签最多一条在跑
        for conn_id in mine:
            await self._db.execute(zone.owner, f"KILL QUERY {conn_id}")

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

    async def view_rows(
        self, database: str, view: str, columns: Sequence[str]
    ) -> list[tuple[object, ...]]:
        db, name = identifier(database), identifier(view)
        found = await self._db.scalar(
            WarehouseRole.ADMIN,
            "SELECT COUNT(*) FROM information_schema.columns "
            f"WHERE TABLE_SCHEMA = '{db}' AND TABLE_NAME = '{name}' "
            f"AND COLUMN_NAME IN ({', '.join(literal(c) for c in columns)})",
        )
        if int(found or 0) < len(columns):
            return []
        listed = ", ".join(f"`{identifier(c)}`" for c in columns)
        rows = await self._db.query(WarehouseRole.ADMIN, f"SELECT {listed} FROM `{db}`.`{name}`")
        return [tuple(r[c] for c in columns) for r in rows]

    async def drop_reader(self, account: str) -> None:
        who = identifier(account)
        await self._db.execute(WarehouseRole.ADMIN, f"DROP USER IF EXISTS '{who}'")
        rows = await self._db.query(WarehouseRole.ADMIN, "SHOW FULL PROCESSLIST")
        # 逐个：旧版本每家企业一个账号，建的时候就限了最多几个连接
        for conn_id in [int(r["Id"]) for r in rows if r.get("User") == who]:
            try:
                await self._db.execute(WarehouseRole.ADMIN, f"KILL {conn_id}")
            except WarehouseError as exc:
                if exc.kind is not WarehouseErrorKind.REJECTED:
                    raise

    async def absorb(
        self, table: TableSpec, tenant_uuid: UUID, identity: Mapping[str, str], label: str
    ) -> None:
        if (await self.status(label)).state is LoadState.FINISHED or not await self._has(table):
            return
        cols = ", ".join(f"`{c}`" for c in table.column_names)
        values = ", ".join(
            literal(identity[c]) if c in identity else f"`{c}`" for c in table.column_names
        )
        await self._db.execute(
            table.zone.owner,
            f"INSERT INTO {table.ref} WITH LABEL `{identifier(label)}` ({cols}) "
            f"SELECT {values} FROM {table.ref} WHERE `tenant_uuid` = '{tenant_uuid}'",
        )

    async def delete_tenant_rows(self, table: TableSpec, tenant_uuid: UUID) -> None:
        try:
            await self._db.execute(
                WarehouseRole.ADMIN, f"DELETE FROM {table.ref} WHERE tenant_uuid = '{tenant_uuid}'"
            )
        except WarehouseError as exc:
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
