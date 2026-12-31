from __future__ import annotations

import re
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from typing import Final

import sqlglot
from sqlglot import exp
from sqlglot.errors import ErrorLevel, ParseError, SqlglotError, TokenError
from sqlglot.tokens import Token, TokenType

from .allow import AllowList
from .contract import PLATFORM_VIEWS, TENANT_VIEWS
from .errors import SqlRefused
from .i18n import t
from .model import DataView

__all__ = ["DIALECT", "SQL_MAX", "Source", "SqlReader", "SqlTree", "is_given", "line_of"]

DIALECT: Final = "starrocks"
SQL_MAX: Final = 20_000
DEPTH_MAX: Final = 60
NODES_MAX: Final = 6_000

_BAD_NAME = re.compile(r"""['"`\\;]|--|/\*|[\x00-\x1f\x7f]""")
_RESERVED = frozenset({TENANT_VIEWS, PLATFORM_VIEWS})
_NAME_MAX = 128


@dataclass(frozen=True)
class Source:
    table: exp.Table
    view: DataView


@dataclass(frozen=True)
class SqlTree:
    root: exp.Query
    sources: tuple[Source, ...]

    @property
    def views(self) -> tuple[DataView, ...]:
        return tuple({s.view.name: s.view for s in self.sources}.values())


class SqlReader:
    def __init__(self, allow: AllowList | None = None) -> None:
        self._allow = allow or AllowList()

    def read(self, sql: str, known: Mapping[str, DataView]) -> SqlTree:
        if not sql.strip():
            raise SqlRefused(t("sql.empty"))
        if len(sql) > SQL_MAX:
            raise SqlRefused(t("sql.tooLong", count=SQL_MAX))
        try:
            root = self._parse(sql)
            if sum(1 for _ in root.walk()) > NODES_MAX:
                raise SqlRefused(t("sql.tooComplex"))
            self._check(root, sql)
            self._names(root)
            return SqlTree(root, tuple(self._sources(root, known)))
        except RecursionError as exc:
            raise SqlRefused(t("sql.tooComplex")) from exc

    @staticmethod
    def _parse(sql: str) -> exp.Query:
        try:
            _no_orders_inside(sqlglot.tokenize(sql, read=DIALECT))
            found = sqlglot.parse(sql, read=DIALECT, error_level=ErrorLevel.IMMEDIATE)
        except TokenError as exc:
            raise SqlRefused(t("sql.notClosed")) from exc
        except ParseError as exc:
            raise _misplaced(exc) from exc
        except SqlglotError as exc:
            raise SqlRefused(t("sql.unreadable")) from exc
        statements = [s for s in found if s is not None]
        if not statements:
            raise SqlRefused(t("sql.empty"))
        if len(statements) > 1:
            raise SqlRefused(t("sql.onlyOne"))
        root = statements[0]
        if not isinstance(root, exp.Select | exp.SetOperation):
            raise SqlRefused(t("sql.onlySelect"))
        return root

    def _check(self, root: exp.Query, sql: str) -> None:
        for table in root.find_all(exp.Table):
            if table.args.get("db") or table.args.get("catalog"):
                raise SqlRefused(t("sql.noDatabase", name=_dotted(table)), line_of(table))
        refused = next(self._allow.refused(root, sql), None)
        if refused is None:
            return
        line = line_of(refused.node)
        if refused.function:
            raise SqlRefused(t("sql.function", name=refused.function), line)
        raise SqlRefused(t("sql.shape", what=_excerpt(refused.node)), line)

    @staticmethod
    def _names(root: exp.Query) -> None:
        for name in root.find_all(exp.Identifier):
            said = name.name
            if not said or len(said) > _NAME_MAX or _BAD_NAME.search(said):
                raise SqlRefused(t("sql.badName"), line_of(name))
            if said.lower() in _RESERVED:
                raise SqlRefused(t("sql.reserved", name=said), line_of(name))

    @staticmethod
    def _sources(root: exp.Query, known: Mapping[str, DataView]) -> Iterator[Source]:
        for with_ in root.find_all(exp.With):
            taken: set[str] = set()
            for cte in with_.expressions:
                name = cte.alias.lower()
                if name in known:
                    raise SqlRefused(t("sql.namedLikeView", name=cte.alias), line_of(cte))
                if name in taken:
                    raise SqlRefused(t("sql.namedTwice", name=cte.alias), line_of(cte))
                taken.add(name)
        found = False
        for table in list(root.find_all(exp.Table)):
            if is_given(table):
                continue
            view = known.get(table.name) or known.get(table.name.lower())
            if view is None:
                raise SqlRefused(t("sql.noView", name=table.name), line_of(table))
            found = True
            yield Source(table, view)
        if not found:
            raise SqlRefused(t("sql.fromNothing"))


def _no_orders_inside(tokens: list[Token]) -> None:
    depth = 0
    for token in tokens:
        if token.token_type is TokenType.HINT or any(c[:1] in "!+" for c in token.comments if c):
            raise SqlRefused(t("sql.hint"), token.line)
        if token.token_type is TokenType.L_PAREN:
            depth += 1
            if depth > DEPTH_MAX:
                raise SqlRefused(t("sql.tooComplex"), token.line)
        elif token.token_type is TokenType.R_PAREN:
            depth -= 1


def is_given(table: exp.Table) -> bool:
    wanted = table.name.lower()
    inner: exp.Expr = table
    outer = table.parent
    while outer is not None:
        if isinstance(outer, exp.With):
            for cte in outer.expressions:
                if cte is inner:
                    break
                if cte.alias.lower() == wanted:
                    return True
        with_ = outer.args.get("with_")
        if (
            with_ is not None
            and with_ is not inner
            and any(c.alias.lower() == wanted for c in with_.expressions)
        ):
            return True
        inner, outer = outer, outer.parent
    return False


def _misplaced(exc: ParseError) -> SqlRefused:
    first = exc.errors[0] if exc.errors else {}
    near = str(first.get("highlight") or "").strip()
    line = int(first.get("line") or 0)
    return SqlRefused(t("sql.near", near=near) if near else t("sql.unreadable"), line)


def line_of(node: exp.Expr) -> int:
    for one in node.walk():
        if isinstance(line := one.meta.get("line"), int):
            return line
    return 0


def _dotted(table: exp.Table) -> str:
    return ".".join(p.name for p in table.parts)


def _excerpt(node: exp.Expr) -> str:
    try:
        said = node.sql(dialect=DIALECT, comments=False, unsupported_level=ErrorLevel.IGNORE)
    except SqlglotError:
        said = type(node).__name__
    return said if len(said) <= 60 else said[:57] + "…"
