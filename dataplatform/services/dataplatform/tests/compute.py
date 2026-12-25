from __future__ import annotations

from datetime import date
from typing import Any

from atlas_dataplatform.warehouse import Staging, TableSpec, Zone
from fakes import FakeWarehouse, Row
from sqlglot import exp, parse_one
from sqlglot.executor import execute
from sqlglot.executor.env import ENV
from sqlglot.executor.table import Table

__all__ = ["ComputingWarehouse"]


def _max_by(values: Any, keys: Any) -> Any:
    pairs = [(k, v) for v, k in zip(values, keys, strict=True) if k is not None]
    return max(pairs, key=lambda p: p[0])[1] if pairs else None


ENV.setdefault("ARGMAX", _max_by)


class ComputingWarehouse(FakeWarehouse):
    def __init__(self) -> None:
        super().__init__()
        self.specs: dict[str, TableSpec] = {}

    async def ensure(self, table: TableSpec) -> None:
        await super().ensure(table)
        self.specs[table.name] = table

    def _tables(self, zone: Zone) -> dict[str, Table]:
        out = {}
        for name, spec in self.specs.items():
            if spec.zone is zone:
                cols = spec.column_names
                rows = [r for (t, _), part in self.live.items() if t == name for r in part]
                out[name] = Table(cols, [tuple(r.get(c) for c in cols) for r in rows])
        return out

    def _run(self, select: str) -> list[tuple[Any, ...]]:
        tree = parse_one(select, read="starrocks")
        for t in tree.find_all(exp.Table):
            t.set("db", None)
        tables = self._tables(Zone.RAW) | self._tables(Zone.MODELED)
        used = {t.name for t in tree.find_all(exp.Table)} & tables.keys()
        types = {n: {c.name: c.type for c in self.specs[n].columns} for n in used}
        return execute(
            tree, schema=types, dialect="starrocks", tables={n: tables[n] for n in used}
        ).rows

    async def insert(self, staging: Staging, select: str, label: str) -> None:
        names = staging.table.column_names

        def result(_day: date) -> list[Row]:
            return [dict(zip(names, r, strict=True)) for r in self._run(select)]

        self.results[staging.table.name] = result
        await super().insert(staging, select, label)

    def read(self, database: str, view: str) -> list[Row]:
        spec = next(v for v in self.databases[database] if v.name == view)
        names = [c.name for c in spec.columns]
        return [dict(zip(names, r, strict=True)) for r in self._run(spec.select)]
