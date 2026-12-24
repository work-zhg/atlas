"""SqlInspector：把加工 SQL 解析成语法树，读出用到哪些表，检查隔离规则。

中间层里所有企业的数据是混在一起的。漏一个企业编号，就可能把乙的人名带进甲的数据，而且结果看上去
完全正常，后面的视图也拦不住。所以：

    每个 SELECT 都要原样带出 tenant_uuid（不能是算出来的）
    每个 JOIN 都要有「两边 tenant_uuid 相等」，而且是必须成立的条件（不能放在 OR 里）
    GROUP BY 要含 tenant_uuid；有聚合就要有 GROUP BY；窗口函数的 PARTITION BY 也一样
    只能从表和 FROM 里的子查询取数：条件里的子查询没法保证企业编号对得上，一律改写成 JOIN
    不许用表函数（FILES 能直接读对象存储和机器上的文件，不看表权限）
    表名不带库名：在哪个库由平台决定

★ 只看语法树，不靠找字符串。代码合并前（测试里）和服务启动时各查一次。
"""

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
    """是企业编号这一列时，它写在哪张表（别名）名下；不是时 None。"""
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

    # ── 用到哪些表

    def tables(self) -> list[str]:
        """读了哪些表（不含 WITH 起的名字和自己）。自己读自己是「在上一版上累加」，不算上游。"""
        ctes = {c.alias for c in self.tree.find_all(exp.CTE)}
        names = {t.name for t in self.tree.find_all(exp.Table)}
        return sorted(names - ctes - {self.definition.code})

    # ── 检查

    def check(self) -> list[Violation]:
        code = self.definition.code
        if self._many or not isinstance(self.tree, exp.Query):
            return [Violation(code, "只能写一条 SELECT")]
        return [*self._sources(), *self._selects(), *self._output()]

    def _sources(self) -> Iterator[Violation]:
        for t in self.tree.find_all(exp.Table):
            if not isinstance(t.this, exp.Identifier):
                yield Violation(_short(t), "不能用表函数")
            elif t.db or t.catalog:
                yield Violation(_short(t), "表名不带库名")
        for u in self.tree.find_all(exp.UDTF, exp.Lateral):
            yield Violation(_short(u), "不能用表函数")
        for sub in self.tree.find_all(exp.Subquery, exp.Exists, exp.In):
            nested = sub.args.get("query") if isinstance(sub, exp.In) else sub
            if nested is None:
                continue
            in_from = isinstance(sub, exp.Subquery) and isinstance(
                sub.parent, exp.From | exp.Join | exp.SetOperation
            )
            if not in_from:
                yield Violation(_short(sub), "子查询只能放在 FROM 里，条件里的改写成 JOIN")

    def _selects(self) -> Iterator[Violation]:
        for select in self.tree.find_all(exp.Select):
            where = _short(select)
            out = [e for e in select.expressions if e.alias_or_name == TENANT]
            if len(out) != 1 or not _is_tenant(out[0].unalias()):
                yield Violation(where, f"要原样带出 {TENANT}")
            yield from self._joins(select)
            yield from self._groups(select, where)

    def _joins(self, select: exp.Select) -> Iterator[Violation]:
        source = select.args.get("from_") or select.args.get("from")
        seen = {source.this.alias_or_name} if source is not None else set()
        for join in select.args.get("joins") or []:
            name = join.this.alias_or_name
            on = join.args.get("on")
            if on is None or not any(self._links(c, name, seen) for c in _all_of(on)):
                yield Violation(_short(join), f"要带上两边 {TENANT} 相等")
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
            yield Violation(where, f"有聚合就要按 {TENANT} 分组")
        if group is not None and not any(_is_tenant(k) for k in group.expressions):
            yield Violation(where, f"GROUP BY 要含 {TENANT}")
        for w in own:
            if isinstance(w, exp.Window) and not any(
                _is_tenant(k) for k in w.args.get("partition_by") or []
            ):
                yield Violation(_short(w), f"PARTITION BY 要含 {TENANT}")

    def _output(self) -> Iterator[Violation]:
        code = self.definition.code
        got = [e.alias_or_name for e in self.tree.selects]  # type: ignore[attr-defined]
        want = [c.name for c in self.definition.columns]
        if got != want:
            yield Violation(code, f"查出来的列是 {got}，说明里写的是 {want}：名字和顺序要一致")
        params = {p.name for p in self.tree.find_all(exp.Placeholder)}
        if params != {DATE_PARAM}:
            yield Violation(code, f"要用 :{DATE_PARAM} 限定业务日期，不能有别的参数")

    # ── 填上业务日期和库名

    def render(self, biz_date: date, zone_of: Callable[[str], Zone]) -> str:
        """zone_of：一张表在平台原始库还是加工库。"""
        tree = self.tree.copy()
        ctes = {c.alias for c in tree.find_all(exp.CTE)}
        for t in tree.find_all(exp.Table):
            if t.name not in ctes:
                t.set("db", exp.to_identifier(zone_of(t.name).value))
        for p in list(tree.find_all(exp.Placeholder)):
            p.replace(exp.Literal.string(biz_date.isoformat()))
        return tree.sql(_DIALECT)


def _all_of(on: exp.Expr) -> list[exp.Expr]:
    """必须同时成立的条件：只拆 AND，OR 里的不算。"""
    node = on.unnest()
    return list(node.flatten()) if isinstance(node, exp.And) else [node]


def _own(select: exp.Select) -> Iterator[exp.Expr]:
    """这个 SELECT 自己的表达式，不含 FROM 里子查询的。"""
    for node in select.walk():
        if node is not select and node.find_ancestor(exp.Select) is select:
            yield node
