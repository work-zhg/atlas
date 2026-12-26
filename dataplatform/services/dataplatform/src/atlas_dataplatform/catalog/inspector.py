from __future__ import annotations

from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import date

import sqlglot
from sqlglot import exp

from ..warehouse import Zone
from .definitions import TransformFile

__all__ = ["SqlInspector", "Violation"]

TENANT = "tenant_uuid"
DATE_PARAM = "biz_date"
_DIALECT = "starrocks"


@dataclass(frozen=True)
class Violation:
    where: str
    why: str

    def __str__(self) -> str:
        return f"{self.where}：{self.why}"


def _tenant_of(node: exp.Expr) -> str | None:
    return node.table if isinstance(node, exp.Column) and node.name == TENANT else None


def _is_tenant(node: exp.Expr) -> bool:
    return _tenant_of(node) is not None


def _short(node: exp.Expr) -> str:
    text = node.sql(_DIALECT)
    return text if len(text) <= 80 else text[:77] + "…"


class SqlInspector:
    def __init__(self, definition: TransformFile) -> None:
        self.definition = definition
        statements = [s for s in sqlglot.parse(definition.sql, read=_DIALECT) if s is not None]
        self._many = len(statements) != 1
        self.tree: exp.Expr = statements[0] if statements else exp.Select()

    def tables(self) -> list[str]:
        ctes = {c.alias for c in self.tree.find_all(exp.CTE)}
        names = {t.name for t in self.tree.find_all(exp.Table)}
        return sorted(names - ctes - {self.definition.code})

    def check(self) -> list[Violation]:
        code = self.definition.code
        if self._many or not isinstance(self.tree, exp.Query):
            return [Violation(code, "仅支持单条 SELECT")]
        return [*self._sources(), *self._selects(), *self._output()]

    def _sources(self) -> Iterator[Violation]:
        for t in self.tree.find_all(exp.Table):
            if not isinstance(t.this, exp.Identifier):
                yield Violation(_short(t), "不支持表函数")
            elif t.db or t.catalog:
                yield Violation(_short(t), "表名不能包含库名")
        for u in self.tree.find_all(exp.UDTF, exp.Lateral):
            yield Violation(_short(u), "不支持表函数")
        for sub in self.tree.find_all(exp.Subquery, exp.Exists, exp.In):
            nested = sub.args.get("query") if isinstance(sub, exp.In) else sub
            if nested is None:
                continue
            in_from = isinstance(sub, exp.Subquery) and isinstance(
                sub.parent, exp.From | exp.Join | exp.SetOperation
            )
            if not in_from:
                yield Violation(_short(sub), "子查询仅支持用于 FROM，条件中的子查询请改为 JOIN")

    def _selects(self) -> Iterator[Violation]:
        for select in self.tree.find_all(exp.Select):
            where = _short(select)
            out = [e for e in select.expressions if e.alias_or_name == TENANT]
            if len(out) != 1 or not _is_tenant(out[0].unalias()):
                yield Violation(where, f"必须原样输出 {TENANT}")
            yield from self._joins(select)
            yield from self._groups(select, where)

    def _joins(self, select: exp.Select) -> Iterator[Violation]:
        source = select.args.get("from_") or select.args.get("from")
        seen = {source.this.alias_or_name} if source is not None else set()
        for join in select.args.get("joins") or []:
            name = join.this.alias_or_name
            on = join.args.get("on")
            if on is None or not any(self._links(c, name, seen) for c in _all_of(on)):
                yield Violation(_short(join), f"关联条件必须包含两表 {TENANT} 相等")
            seen.add(name)

    @staticmethod
    def _links(cond: exp.Expr, joined: str, seen: set[str]) -> bool:
        if not isinstance(cond, exp.EQ):
            return False
        left, right = _tenant_of(cond.left), _tenant_of(cond.right)
        if left is None or right is None:
            return False
        sides = {left, right}
        return joined in sides and len(sides) == 2 and bool(sides & seen)

    def _groups(self, select: exp.Select, where: str) -> Iterator[Violation]:
        group = select.args.get("group")
        own = list(_own(select))
        plain = [a for a in own if isinstance(a, exp.AggFunc) and not a.find_ancestor(exp.Window)]
        if group is None and plain:
            yield Violation(where, f"使用聚合时必须按 {TENANT} 分组")
        if group is not None and not any(_is_tenant(k) for k in group.expressions):
            yield Violation(where, f"GROUP BY 必须包含 {TENANT}")
        for w in own:
            if isinstance(w, exp.Window) and not any(
                _is_tenant(k) for k in w.args.get("partition_by") or []
            ):
                yield Violation(_short(w), f"PARTITION BY 必须包含 {TENANT}")

    def _output(self) -> Iterator[Violation]:
        code = self.definition.code
        got = [e.alias_or_name for e in self.tree.selects]  # type: ignore[attr-defined]
        want = [c.name for c in self.definition.columns]
        if got != want:
            yield Violation(code, f"输出列为 {got}，与说明中的 {want} 不一致")
        params = {p.name for p in self.tree.find_all(exp.Placeholder)}
        if params != {DATE_PARAM}:
            yield Violation(code, f"必须使用 :{DATE_PARAM} 限定业务日期，且不能包含其他参数")

    def render(self, biz_date: date, zone_of: Callable[[str], Zone]) -> str:
        tree = self.tree.copy()
        ctes = {c.alias for c in tree.find_all(exp.CTE)}
        for t in tree.find_all(exp.Table):
            if t.name not in ctes:
                t.set("db", exp.to_identifier(zone_of(t.name).value))
        for p in list(tree.find_all(exp.Placeholder)):
            p.replace(exp.Literal.string(biz_date.isoformat()))
        return tree.sql(_DIALECT)


def _all_of(on: exp.Expr) -> list[exp.Expr]:
    node = on.unnest()
    return list(node.flatten()) if isinstance(node, exp.And) else [node]


def _own(select: exp.Select) -> Iterator[exp.Expr]:
    for node in select.walk():
        if node is not select and node.find_ancestor(exp.Select) is select:
            yield node
