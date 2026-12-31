from __future__ import annotations

import re
from collections.abc import Mapping
from datetime import datetime
from typing import Final

from sqlglot import exp
from sqlglot.errors import ErrorLevel, UnsupportedError

from .allow import NOW_NAMES, NOW_NODES
from .contract import TENANT_COLUMN
from .errors import SqlRefused
from .i18n import t
from .model import Asker, DataView, ViewKind
from .reader import DIALECT, SqlTree

__all__ = ["TenantFilter"]

_WHOLE: Final = re.compile(r"-?\d+")
_COUNTED: Final[Mapping[type[exp.Expr], str]] = {
    exp.Interval: "this",
    exp.DateAdd: "expression",
    exp.DateSub: "expression",
    exp.TimestampAdd: "expression",
}


class TenantFilter:
    @staticmethod
    def apply(tree: SqlTree, asker: Asker, until: datetime) -> str:
        root = tree.root.copy()
        copies = dict(zip(map(id, tree.root.walk()), root.walk(), strict=True))
        for source in tree.sources:
            _swap(copies[id(source.table)], source.view, asker)
        for node in list(root.walk()):
            _settle(node, until)
        try:
            return root.sql(
                dialect=DIALECT,
                identify=True,
                comments=False,
                pretty=True,
                unsupported_level=ErrorLevel.RAISE,
            )
        except UnsupportedError as exc:
            raise SqlRefused(t("sql.unreadable")) from exc
        except RecursionError as exc:
            raise SqlRefused(t("sql.tooComplex")) from exc


def _swap(table: exp.Expr, view: DataView, asker: Asker) -> None:
    alias = table.args.get("alias") or exp.TableAlias(this=exp.to_identifier(table.name))
    whole = exp.Table(
        this=exp.to_identifier(view.name, quoted=True),
        db=exp.to_identifier(view.kind.database, quoted=True),
    )
    if view.kind is ViewKind.PLATFORM:
        whole.set("alias", alias)
        table.replace(whole)
        return
    own = exp.EQ(
        this=exp.Column(this=exp.to_identifier(TENANT_COLUMN, quoted=True)),
        expression=exp.Literal.string(str(asker.tenant_uuid)),
    )
    rows = exp.Select(
        expressions=[exp.Star()], from_=exp.From(this=whole), where=exp.Where(this=own)
    )
    table.replace(exp.Subquery(this=rows, alias=alias))


def _settle(node: exp.Expr, until: datetime) -> None:
    if isinstance(node, exp.CurrentDate):
        node.replace(_moment(f"{until:%Y-%m-%d}", "DATE"))
        return
    named = node.name.upper() if isinstance(node, exp.Anonymous) else ""
    if isinstance(node, NOW_NODES) or named in NOW_NAMES:
        node.replace(_moment(f"{until:%Y-%m-%d %H:%M:%S}", "DATETIME"))
    elif named == "UNIX_TIMESTAMP" and not node.expressions:
        node.set("expressions", [_moment(f"{until:%Y-%m-%d %H:%M:%S}", "DATETIME")])
    elif isinstance(node, exp.TimestampTrunc | exp.DateDiff) and node.args.get("unit"):
        node.replace(_by_unit(node))
    elif part := _COUNTED.get(type(node)):
        count = node.args.get(part)
        if isinstance(count, exp.Literal) and _WHOLE.fullmatch(count.name):
            node.set(part, exp.Literal.number(count.name))


def _by_unit(node: exp.TimestampTrunc | exp.DateDiff) -> exp.Expr:
    unit = exp.Literal.string(node.args["unit"].name.lower())
    if isinstance(node, exp.TimestampTrunc):
        return exp.Anonymous(this="DATE_TRUNC", expressions=[unit, node.this])
    return exp.Anonymous(this="DATE_DIFF", expressions=[unit, node.this, node.expression])


def _moment(said: str, kind: str) -> exp.Expr:
    return exp.Cast(this=exp.Literal.string(said), to=exp.DataType.build(kind, dialect=DIALECT))
