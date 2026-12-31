from __future__ import annotations

import re
from collections import Counter
from collections.abc import Iterable
from typing import Final
from uuid import UUID

import sqlglot
from sqlglot import exp
from sqlglot.errors import SqlglotError

from .contract import PLATFORM_VIEWS, TENANT_VIEWS
from .errors import CheckFailed
from .model import Asker, DataView, ViewKind

__all__ = ["RewriteCheck"]

_QUOTED: Final = re.compile(r"'(?:[^'\\]|''|\\.)*'", re.DOTALL)
_COMMENT: Final = re.compile(r"/\*|--|#")


class RewriteCheck:
    @staticmethod
    def verify(text: str, asker: Asker, views: Iterable[DataView]) -> None:
        wanted = Counter((v.kind, v.name) for v in views)
        if any(kind is ViewKind.PLATFORM for kind, _ in wanted) and not asker.platform:
            raise CheckFailed()
        if _by_letters(text, asker.tenant_uuid) != wanted:
            raise CheckFailed()
        if _by_structure(text, asker.tenant_uuid) != wanted:
            raise CheckFailed()


def _by_letters(text: str, tenant: UUID) -> Counter[tuple[ViewKind, str]] | None:
    mine = f"'{tenant}'"
    bare = _QUOTED.sub(lambda m: m[0] if m[0] == mine else "''", text)
    if ";" in bare or _COMMENT.search(bare):
        return None
    own = re.findall(
        rf"\(\s*SELECT\s+\*\s+FROM\s+`{TENANT_VIEWS}`\.`(\w+)`\s+"
        rf"WHERE\s+`tenant_uuid`\s*=\s*{re.escape(mine)}\s*\)",
        bare,
    )
    whole = re.findall(rf"`{PLATFORM_VIEWS}`\.`(\w+)`", bare)
    if len(own) != bare.count(TENANT_VIEWS) or len(whole) != bare.count(PLATFORM_VIEWS):
        return None
    return Counter(
        [(ViewKind.TENANT, name) for name in own] + [(ViewKind.PLATFORM, name) for name in whole]
    )


def _by_structure(text: str, tenant: UUID) -> Counter[tuple[ViewKind, str]] | None:
    try:
        statements = sqlglot.parse(text, read="starrocks")
    except (SqlglotError, RecursionError):
        return None
    if len(statements) != 1 or not isinstance(statements[0], exp.Select | exp.SetOperation):
        return None
    found: Counter[tuple[ViewKind, str]] = Counter()
    for table in statements[0].find_all(exp.Table):
        database = table.db
        if table.catalog:
            return None
        if database == TENANT_VIEWS:
            if not _only_own_rows(table, tenant):
                return None
            found[ViewKind.TENANT, table.name] += 1
        elif database == PLATFORM_VIEWS:
            found[ViewKind.PLATFORM, table.name] += 1
        elif database or not _named_above(table):
            return None
    return found


def _only_own_rows(table: exp.Table, tenant: UUID) -> bool:
    source = table.parent
    rows = source.parent if isinstance(source, exp.From) else None
    if not isinstance(rows, exp.Select) or not isinstance(rows.parent, exp.Subquery):
        return False
    if table.args.get("alias") or not rows.parent.alias:
        return False
    if {k for k, v in rows.args.items() if v} != {"expressions", "from_", "where"}:
        return False
    if len(rows.expressions) != 1 or type(rows.expressions[0]) is not exp.Star:
        return False
    condition = rows.args["where"].this
    if type(condition) is not exp.EQ:
        return False
    left, right = condition.left, condition.right
    return (
        type(left) is exp.Column
        and left.name == "tenant_uuid"
        and set(left.args) == {"this"}
        and type(right) is exp.Literal
        and right.is_string
        and right.this == str(tenant)
    )


def _named_above(table: exp.Table) -> bool:
    given = {
        cte.alias.lower()
        for above in _ancestors(table)
        for cte in getattr(above.args.get("with_"), "expressions", ())
    }
    return table.name.lower() in given


def _ancestors(node: exp.Expr) -> Iterable[exp.Expr]:
    while (above := node.parent) is not None:
        yield above
        node = above
