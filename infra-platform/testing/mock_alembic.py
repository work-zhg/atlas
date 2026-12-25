from __future__ import annotations

from collections.abc import Mapping
from types import ModuleType, SimpleNamespace
from typing import Any

import alembic.op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

__all__ = ["MockOp", "differences", "run"]


class _Rows(list[Any]):
    def scalars(self) -> list[Any]:
        return [next(iter(vars(r).values())) if isinstance(r, SimpleNamespace) else r for r in self]

    def scalar(self) -> Any:
        found = self.scalars()
        return found[0] if found else None

    all = mappings = lambda self: self

    def first(self) -> Any:
        return self[0] if self else None


class MockOp:
    def __init__(self, answers: Mapping[str, list[dict[str, Any]]]) -> None:
        self.answers = answers
        self.statements: list[tuple[str, Any]] = []
        self.calls: list[tuple[str, tuple[Any, ...], dict[str, Any]]] = []
        self.metadata = sa.MetaData()
        self.dialect = postgresql.dialect()

    def __getattr__(self, name: str) -> Any:
        def record(*args: Any, **kw: Any) -> None:
            self.calls.append((name, args, kw))

        return record

    def f(self, name: str) -> str:
        return name

    def get_bind(self) -> MockOp:
        return self

    def execute(self, statement: Any, params: Any = None) -> _Rows:
        sql = str(statement)
        self.statements.append((sql, params))
        self.calls.append(("execute", (sql,), {}))
        hits = [rows for part, rows in self.answers.items() if part in sql]
        return _Rows(SimpleNamespace(**row) for row in (hits[0] if hits else []))

    def create_table(self, name: str, *items: Any, **kw: Any) -> sa.Table:
        self.calls.append(("create_table", (name,), {}))
        return sa.Table(name, self.metadata, *items, **kw)

    def create_index(self, name: str | None, table: str, columns: list[Any], **kw: Any) -> None:
        self.calls.append(("create_index", (name, table, columns), kw))
        if table in self.metadata.tables:
            own = self.metadata.tables[table]
            sa.Index(name, *[own.c[c] if isinstance(c, str) else c for c in columns], **kw)

    def steps(self, table: str) -> list[str]:
        out = []
        for name, args, _kw in self.calls:
            words = [a.name if isinstance(a, sa.Column) else str(a) for a in args]
            if any(w == table or f" {table} " in f" {w} " for w in words):
                out.append(" ".join([name, *[w for w in words if w != table]]))
        return out


def run(
    module: ModuleType, direction: str = "upgrade", *, answers: Mapping[str, Any] | None = None
) -> MockOp:
    op, real = MockOp(answers or {}), module.op
    get_bind = alembic.op.get_bind
    module.op, alembic.op.get_bind = op, op.get_bind  # type: ignore[attr-defined]
    try:
        getattr(module, direction)()
    finally:
        module.op, alembic.op.get_bind = real, get_bind  # type: ignore[attr-defined]
    return op


def _shape(table: sa.Table) -> dict[str, Any]:
    dialect = postgresql.dialect()
    columns = {
        f"列 {c.name}": (c.type.compile(dialect), bool(c.nullable), bool(c.primary_key))
        for c in table.columns
    }
    indexes = {
        f"索引 {i.name}": ([str(getattr(e, "name", e)) for e in i.expressions], bool(i.unique))
        for i in table.indexes
    }
    uniques = {
        f"唯一 {sorted(c.name for c in u.columns)}": True
        for u in table.constraints
        if isinstance(u, sa.UniqueConstraint)
    }
    return columns | indexes | uniques


def differences(built: sa.MetaData, declared: sa.MetaData) -> list[str]:
    out = [f"多了或少了表 {t}" for t in sorted(set(built.tables) ^ set(declared.tables))]
    for name in sorted(set(built.tables) & set(declared.tables)):
        got, want = _shape(built.tables[name]), _shape(declared.tables[name])
        out += [
            f"{name} {k}：迁移 {got.get(k)}，模型 {want.get(k)}"
            for k in sorted(set(got) | set(want))
            if got.get(k) != want.get(k)
        ]
    return out
