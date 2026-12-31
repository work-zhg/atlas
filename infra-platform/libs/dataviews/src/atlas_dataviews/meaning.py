from __future__ import annotations

from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field
from typing import Final

from sqlglot import exp

from .errors import SqlRefused
from .i18n import t
from .model import DataView, Meaning, spoken
from .reader import SqlTree, is_given, line_of

__all__ = ["Meanings"]


NOTHING: Final = Meaning()

type Fields = Mapping[str, Meaning]

_SAME: Final = (
    exp.Sum,
    exp.AnyValue,
    exp.Round,
    exp.Abs,
    exp.Ceil,
    exp.Floor,
    exp.Trunc,
    exp.Coalesce,
    exp.Nullif,
    exp.Neg,
    exp.Paren,
    exp.Cast,
    exp.Window,
    exp.Lag,
    exp.Lead,
    exp.FirstValue,
    exp.LastValue,
)


def _kind_of(title: str, node: exp.Expr) -> str:
    if isinstance(node, exp.Avg):
        return t("meaning.average", title=title)
    if isinstance(node, exp.Min):
        return t("meaning.least", title=title)
    return t("meaning.most", title=title)


@dataclass
class _Scope:
    sources: dict[str, Fields]
    outer: _Scope | None = None
    named: frozenset[str] = frozenset()

    def find(self, column: exp.Column) -> Meaning | None:
        name, table = column.name.lower(), column.table.lower()
        if table:
            fields = self.sources.get(table)
            if fields is not None:
                return fields.get(name)
        else:
            for fields in self.sources.values():
                if name in fields:
                    return fields[name]
            if name in self.named:
                return NOTHING
        return self.outer.find(column) if self.outer else None


@dataclass
class Meanings:
    tree: SqlTree
    used: set[str] = field(default_factory=set)
    _views: dict[int, DataView] = field(init=False)

    def __post_init__(self) -> None:
        self._views = {id(s.table): s.view for s in self.tree.sources}

    def columns(self) -> dict[str, Meaning]:
        return dict(self._query(self.tree.root, {}, None))

    def _query(self, query: exp.Expr, given: Mapping[str, Fields], outer: _Scope | None) -> Fields:
        with_ = query.args.get("with_")
        known = dict(given)
        for cte in with_.expressions if with_ is not None else ():
            known[cte.alias.lower()] = _renamed(cte, self._query(cte.this, known, outer))
        if isinstance(query, exp.Subquery):
            return self._query(query.this, known, outer)
        if isinstance(query, exp.SetOperation):
            left = self._query(query.this, known, outer)
            self._query(query.expression, known, outer)
            return left
        assert isinstance(query, exp.Select)
        return self._select(query, known, outer)

    def _select(
        self, query: exp.Select, given: Mapping[str, Fields], outer: _Scope | None
    ) -> Fields:
        scope = _Scope({}, outer)
        tables = [query.args["from_"].this] if query.args.get("from_") else []
        tables += [j.this for j in query.args.get("joins") or ()]
        for table in tables:
            name = (table.alias or table.name).lower()
            if name in scope.sources:
                raise SqlRefused(t("sql.sameAlias", name=table.alias or table.name), line_of(table))
            scope.sources[name] = self._source(table, given, outer)
        scope.named = frozenset(e.alias.lower() for e in query.expressions if e.alias)
        for part, node in _own(query):
            if isinstance(node, exp.Column) and not isinstance(node.this, exp.Star):
                if part == "order" and not node.table and node.name.lower() in scope.named:
                    continue
                found = scope.find(node)
                if found is None:
                    raise SqlRefused(t("sql.noField", name=_written(node)), line_of(node))
                self.used.add(found.field)
            elif isinstance(node, exp.Query):
                self._query(node, given, scope)
        out: dict[str, Meaning] = {}
        for item in query.expressions:
            for name, meaning in self._item(item, scope):
                out[name if name and name not in out else f"{name} {len(out)}"] = meaning
        return out

    def _source(self, table: exp.Expr, given: Mapping[str, Fields], outer: _Scope | None) -> Fields:
        if isinstance(table, exp.Table):
            if is_given(table):
                fields = given.get(table.name.lower(), {})
            else:
                view = self._views[id(table)]
                fields = {
                    c.name.lower(): Meaning(spoken(c.title), spoken(c.unit), c.name)
                    for c in view.columns
                }
        else:
            fields = self._query(table, given, outer)
        return _renamed(table, fields)

    def _item(self, item: exp.Expr, scope: _Scope) -> list[tuple[str, Meaning]]:
        if isinstance(item, exp.Star) or (
            isinstance(item, exp.Column) and isinstance(item.this, exp.Star)
        ):
            wanted = item.table.lower() if isinstance(item, exp.Column) else ""
            if wanted and wanted not in scope.sources:
                raise SqlRefused(t("sql.noField", name=f"{wanted}.*"), line_of(item))
            picked = [f for name, f in scope.sources.items() if not wanted or name == wanted]
            every = [pair for fields in picked for pair in fields.items()]
            self.used |= {meaning.field for _, meaning in every}
            return every
        if isinstance(item, exp.Alias):
            return [(item.alias.lower(), self._of(item.this, scope))]
        return [(item.name.lower() if isinstance(item, exp.Column) else "", self._of(item, scope))]

    def _of(self, node: exp.Expr, scope: _Scope) -> Meaning:
        if isinstance(node, exp.Column):
            return scope.find(node) or NOTHING
        if isinstance(node, _SAME):
            return self._of(node.this, scope)
        if isinstance(node, exp.If):
            return self._of(node.args["true"], scope)
        if isinstance(node, exp.Avg | exp.Min | exp.Max):
            inner = self._of(node.this, scope)
            return Meaning(_kind_of(inner.title, node), inner.unit) if inner.title else NOTHING
        if isinstance(node, exp.Add | exp.Sub):
            left, right = self._of(node.left, scope), self._of(node.right, scope)
            return Meaning("", left.unit if left.unit == right.unit else "")
        return NOTHING


def _written(column: exp.Column) -> str:
    return ".".join(p.name for p in column.parts)


def _own(query: exp.Select) -> Iterator[tuple[str, exp.Expr]]:
    waiting: list[tuple[str, exp.Expr]] = []
    for part, value in query.args.items():
        if part in ("with_", "from_"):
            continue
        for one in value if isinstance(value, list) else [value]:
            if isinstance(one, exp.Join):
                matched = (one.args.get("on"), *(one.args.get("using") or ()))
                waiting += [(part, m) for m in matched if m]
            elif isinstance(one, exp.Expr):
                waiting.append((part, one))
    while waiting:
        part, node = waiting.pop()
        yield part, node
        if not isinstance(node, exp.Query):
            waiting += [(part, inner) for inner in node.iter_expressions()]


def _renamed(source: exp.Expr, fields: Fields) -> Fields:
    alias = source.args.get("alias")
    names = alias.args.get("columns") if isinstance(alias, exp.TableAlias) else None
    if not names:
        return fields
    if len(names) != len(fields):
        raise SqlRefused(t("sql.columnCount", name=source.alias), line_of(source))
    return {n.name.lower(): m for n, m in zip(names, fields.values(), strict=True)}
