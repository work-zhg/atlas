from __future__ import annotations

import hashlib
from collections.abc import Iterable, Sequence
from typing import Any, Protocol

import sqlalchemy as sa
from sqlalchemy.engine import Connection

from .contract import MANIFEST, SCHEMA, ExportView, column_comment

__all__ = ["check", "drop", "publish", "run_migrations"]


class _Alembic(Protocol):
    def get_head_revision(self) -> Any: ...
    def get_revision_argument(self) -> Any: ...
    def get_context(self) -> Any: ...
    def run_migrations(self) -> None: ...


def _ident(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def _text(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def _run(conn: Connection, statements: Iterable[str]) -> None:
    for sql in statements:
        conn.exec_driver_sql(sql)


def _view_sql(view: ExportView) -> list[str]:
    target = f"{SCHEMA}.{_ident(view.name)}"
    cols = ", ".join(f"{c.expr or _ident(c.name)} AS {_ident(c.name)}" for c in view.columns)
    out = [
        f"CREATE VIEW {target} AS SELECT {cols} FROM {view.source}",
        f"COMMENT ON VIEW {target} IS {_text(view.title)}",
    ]
    out += [
        f"COMMENT ON COLUMN {target}.{_ident(c.name)} IS {_text(column_comment(c.title, c.unit))}"
        for c in view.columns
    ]
    return out


def _manifest_sql(views: Sequence[ExportView], mark: str) -> list[str]:
    rows = ", ".join(
        "({}, {}, {}, {}, {}, {}, {})".format(
            _text(v.name),
            _text(v.title),
            _text(v.description),
            _text(",".join(v.primary_key)),
            _text(v.read_mode.value),
            _text(v.time_column) if v.time_column else "NULL::text",
            _text(v.on_missing.value),
        )
        for v in views
    )
    target = f"{SCHEMA}.{MANIFEST}"
    return [
        f"CREATE VIEW {target} AS SELECT * FROM (VALUES {rows}) AS m"
        "(view_name, title, description, primary_key, read_mode, time_column, on_missing)",
        f"COMMENT ON VIEW {target} IS {_text(mark)}",
    ]


def drop(conn: Connection) -> None:
    names = conn.execute(
        sa.text("SELECT table_name FROM information_schema.views WHERE table_schema = :s"),
        {"s": SCHEMA},
    ).scalars()
    _run(conn, [f"DROP VIEW IF EXISTS {SCHEMA}.{_ident(n)}" for n in list(names)])


def _mark(views: Sequence[ExportView]) -> str:
    statements = [sql for v in views for sql in _view_sql(v)] + _manifest_sql(views, "")
    digest = hashlib.sha256("\n".join(statements).encode()).hexdigest()[:16]
    return f"导出清单：每张导出视图怎么读。声明指纹 {digest}"


def publish(conn: Connection, views: Sequence[ExportView]) -> bool:
    if len({v.name for v in views}) != len(views):
        raise ValueError("导出视图重名")
    mark = _mark(views)
    current = conn.execute(
        sa.text("SELECT obj_description(to_regclass(:m), 'pg_class')"),
        {"m": f"{SCHEMA}.{MANIFEST}"},
    ).scalar()
    if current == mark:
        return False
    _run(conn, [f"CREATE SCHEMA IF NOT EXISTS {SCHEMA}"])
    drop(conn)
    for view in views:
        _run(conn, _view_sql(view))
    _run(conn, _manifest_sql(views, mark))
    return True


def run_migrations(context: _Alembic, conn: Connection, views: Sequence[ExportView]) -> None:
    try:
        target = context.get_revision_argument()
    except KeyError:
        context.run_migrations()
        return
    head = context.get_head_revision()
    state = context.get_context()
    if state.get_current_revision() != head or target not in (head, (head,)):
        drop(conn)
    context.run_migrations()
    if state.get_current_revision() == head:
        publish(conn, views)


def check(conn: Connection, views: Sequence[ExportView]) -> list[str]:
    actual: dict[str, dict[str, str]] = {}
    rows = conn.execute(
        sa.text(
            "SELECT c.relname, a.attname, COALESCE(col_description(c.oid, a.attnum), '') "
            "FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
            "JOIN pg_attribute a ON a.attrelid = c.oid AND a.attnum > 0 AND NOT a.attisdropped "
            "WHERE n.nspname = :s AND c.relkind = 'v'"
        ),
        {"s": SCHEMA},
    )
    for view, column, comment in rows:
        actual.setdefault(view, {})[column] = comment
    problems = []
    if MANIFEST not in actual:
        return ["没有导出清单 export.manifest"]
    listed = set(conn.exec_driver_sql(f"SELECT view_name FROM {SCHEMA}.{MANIFEST}").scalars())
    if listed != {v.name for v in views}:
        problems.append(
            f"清单里的视图是 {sorted(listed)}，声明的是 {sorted(v.name for v in views)}"
        )
    for v in views:
        got = actual.get(v.name)
        if got is None:
            problems.append(f"没有视图 export.{v.name}")
            continue
        want = {c.name: column_comment(c.title, c.unit) for c in v.columns}
        problems += [
            f"export.{v.name}.{name}：说明是「{got.get(name)}」，声明的是「{text}」"
            for name, text in want.items()
            if got.get(name) != text
        ]
        problems += [f"export.{v.name}.{n} 没有声明" for n in got if n not in want]
        conn.exec_driver_sql(f"SELECT * FROM {SCHEMA}.{_ident(v.name)} LIMIT 0")
    return problems
