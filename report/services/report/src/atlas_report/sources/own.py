from __future__ import annotations

from typing import Final

import sqlglot
from sqlglot import exp
from sqlglot.errors import ErrorLevel, ParseError, SqlglotError, TokenError
from sqlglot.tokens import TokenType

from ..connections import DbKind
from ..errors import Invalid
from ..i18n import t

__all__ = ["SqlRefusedHere", "one_query", "trimmed"]

SQL_MAX: Final = 20_000
_DIALECTS = {
    DbKind.POSTGRESQL: "postgres",
    DbKind.DORIS: "doris",
    DbKind.STARROCKS: "starrocks",
}
_WRITES = (exp.Insert, exp.Update, exp.Delete, exp.Merge, exp.Into, exp.Lock, exp.Command, exp.DDL)
_FILLED_IN = (exp.Placeholder, exp.Parameter)


class SqlRefusedHere(Invalid):
    def __init__(self, message: str, line: int = 0) -> None:
        super().__init__("SQL_REFUSED", message, line=line)


def trimmed(sql: str, dialect: str) -> str:
    if not sql.strip():
        raise SqlRefusedHere(t("sql.empty"))
    if len(sql) > SQL_MAX:
        raise SqlRefusedHere(t("sql.tooLong", count=SQL_MAX))
    try:
        tokens = sqlglot.tokenize(sql, read=dialect)
    except TokenError as exc:
        raise SqlRefusedHere(t("sql.notClosed")) from exc
    if not tokens:
        raise SqlRefusedHere(t("sql.empty"))
    end = next((x for x in tokens if x.token_type is TokenType.SEMICOLON), None)
    if end is None:
        return sql.strip()
    if end is not tokens[-1]:
        raise SqlRefusedHere(t("sql.onlyOne"), end.line)
    return sql[: end.start].strip()


def one_query(sql: str, kind: DbKind) -> str:
    dialect = _DIALECTS[kind]
    text = trimmed(sql, dialect)
    hidden = next(
        (
            x
            for x in sqlglot.tokenize(text, read=dialect)
            if x.token_type is TokenType.HINT or any(c[:1] in "!+" for c in x.comments if c)
        ),
        None,
    )
    if hidden is not None:
        raise SqlRefusedHere(t("sql.hint"), hidden.line)
    try:
        found = sqlglot.parse(text, read=dialect, error_level=ErrorLevel.IMMEDIATE)
    except ParseError as exc:
        first = exc.errors[0] if exc.errors else {}
        near = str(first.get("highlight") or "").strip()
        said = t("sql.near", near=near) if near else t("sql.unreadable")
        raise SqlRefusedHere(said, int(first.get("line") or 0)) from exc
    except (SqlglotError, RecursionError) as exc:
        raise SqlRefusedHere(t("sql.unreadable")) from exc
    root = found[0] if len(found) == 1 else None
    if not isinstance(root, exp.Select | exp.SetOperation) or root.find(*_WRITES):
        raise SqlRefusedHere(t("sql.onlySelect"))
    if given := root.find(*_FILLED_IN):
        raise SqlRefusedHere(t("sql.noParameters", name=given.sql(dialect=dialect)))
    return text
