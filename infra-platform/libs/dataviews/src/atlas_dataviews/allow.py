from __future__ import annotations

from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field
from typing import Any, Final

from sqlglot import exp

__all__ = ["NOW_NAMES", "NOW_NODES", "AllowList", "Refused", "written_function"]

NOW_NODES: Final = (
    exp.CurrentDate,
    exp.CurrentTimestamp,
    exp.Localtime,
    exp.Localtimestamp,
)
NOW_NAMES: Final = frozenset({"NOW", "SYSDATE", "CURRENT_TIMESTAMP"})

_NAMED: Final = frozenset(
    {
        "DAYS_ADD",
        "DAYS_DIFF",
        "DAYS_SUB",
        "HOURS_ADD",
        "HOURS_DIFF",
        "HOURS_SUB",
        "MINUTES_ADD",
        "MINUTES_DIFF",
        "MINUTES_SUB",
        "MONTHS_ADD",
        "MONTHS_DIFF",
        "MONTHS_SUB",
        "PERCENTILE_APPROX",
        "SECONDS_DIFF",
        "STR2DATE",
        "SUM_IF",
        "TO_DATE",
        "UNIX_TIMESTAMP",
        "WEEKDAY",
        "WEEKS_ADD",
        "WEEKS_DIFF",
        "WEEKS_SUB",
        "YEARS_ADD",
        "YEARS_DIFF",
        "YEARS_SUB",
    }
)

_FUNCTIONS: Final = frozenset(
    {
        exp.Abs,
        exp.And,
        exp.AnyValue,
        exp.ApproxDistinct,
        exp.ArgMax,
        exp.ArgMin,
        exp.Avg,
        exp.Case,
        exp.Ceil,
        exp.Coalesce,
        exp.Concat,
        exp.ConcatWs,
        exp.Count,
        exp.CountIf,
        exp.CumeDist,
        exp.DateAdd,
        exp.DateDiff,
        exp.DateSub,
        exp.Day,
        exp.DayOfMonth,
        exp.DayOfWeek,
        exp.DayOfYear,
        exp.Dayname,
        exp.DenseRank,
        exp.EndsWith,
        exp.Exists,
        exp.Exp,
        exp.Extract,
        exp.FirstValue,
        exp.Floor,
        exp.Greatest,
        exp.GroupConcat,
        exp.Hour,
        exp.If,
        exp.Lag,
        exp.LastDay,
        exp.LastValue,
        exp.Lead,
        exp.Least,
        exp.Left,
        exp.Length,
        exp.Ln,
        exp.Log,
        exp.Lower,
        exp.Max,
        exp.Min,
        exp.Minute,
        exp.Month,
        exp.Ntile,
        exp.Nullif,
        exp.NumberToStr,
        exp.Or,
        exp.PercentRank,
        exp.PercentileCont,
        exp.Pow,
        exp.Quarter,
        exp.Rank,
        exp.RegexpExtract,
        exp.RegexpLike,
        exp.RegexpReplace,
        exp.Replace,
        exp.Reverse,
        exp.Right,
        exp.Round,
        exp.RowNumber,
        exp.Second,
        exp.Sign,
        exp.SplitPart,
        exp.Sqrt,
        exp.StartsWith,
        exp.StddevPop,
        exp.StddevSamp,
        exp.StrPosition,
        exp.StrToDate,
        exp.Substring,
        exp.SubstringIndex,
        exp.Sum,
        exp.TimeSlice,
        exp.TimeToStr,
        exp.TimestampAdd,
        exp.TimestampDiff,
        exp.TimestampTrunc,
        exp.Trim,
        exp.Trunc,
        exp.TsOrDsToDate,
        exp.TsOrDsToTimestamp,
        exp.UnixToTime,
        exp.Upper,
        exp.Variance,
        exp.VariancePop,
        exp.Week,
        exp.WeekOfYear,
        exp.Xor,
        exp.Year,
    }
)

_TYPES: Final = frozenset(
    {
        exp.DataType.Type.BIGINT,
        exp.DataType.Type.BOOLEAN,
        exp.DataType.Type.CHAR,
        exp.DataType.Type.DATE,
        exp.DataType.Type.DATETIME,
        exp.DataType.Type.DECIMAL,
        exp.DataType.Type.DOUBLE,
        exp.DataType.Type.FLOAT,
        exp.DataType.Type.INT,
        exp.DataType.Type.SMALLINT,
        exp.DataType.Type.TEXT,
        exp.DataType.Type.TIMESTAMP,
        exp.DataType.Type.TINYINT,
        exp.DataType.Type.VARCHAR,
    }
)

_BINARY: Final = ("this", "expression")
_SET: Final = ("with_", "this", "expression", "distinct", "order", "limit", "offset")

_SHAPES: Final[Mapping[type[exp.Expr], frozenset[str]]] = {
    node: frozenset(parts)
    for node, parts in (
        (
            exp.Select,
            (
                "with_",
                "expressions",
                "distinct",
                "from_",
                "joins",
                "where",
                "group",
                "having",
                "qualify",
                "windows",
                "order",
                "limit",
                "offset",
            ),
        ),
        (exp.Union, _SET),
        (exp.Except, _SET),
        (exp.Intersect, _SET),
        (exp.With, ("expressions",)),
        (exp.CTE, ("this", "alias")),
        (exp.Subquery, ("this", "alias", "order", "limit", "offset")),
        (exp.Table, ("this", "alias")),
        (exp.TableAlias, ("this", "columns")),
        (exp.From, ("this",)),
        (exp.Join, ("this", "on", "using", "side", "kind")),
        (exp.Where, ("this",)),
        (exp.Group, ("expressions",)),
        (exp.Having, ("this",)),
        (exp.Qualify, ("this",)),
        (exp.Order, ("this", "expressions")),
        (exp.Ordered, ("this", "desc", "nulls_first")),
        (exp.Limit, ("expression", "offset")),
        (exp.Offset, ("expression",)),
        (exp.Distinct, ("expressions",)),
        (exp.Alias, ("this", "alias")),
        (exp.Column, ("this", "table")),
        (exp.Identifier, ("this", "quoted")),
        (exp.Star, ()),
        (exp.Literal, ("this", "is_string")),
        (exp.Boolean, ("this",)),
        (exp.Null, ()),
        (exp.Paren, ("this",)),
        (exp.Tuple, ("expressions",)),
        (exp.Not, ("this",)),
        (exp.Neg, ("this",)),
        (exp.In, ("this", "expressions", "query")),
        (exp.Between, ("this", "low", "high")),
        (exp.Like, (*_BINARY, "negate")),
        (exp.Escape, _BINARY),
        (exp.Is, (*_BINARY, "negate")),
        (exp.EQ, _BINARY),
        (exp.NEQ, _BINARY),
        (exp.NullSafeEQ, _BINARY),
        (exp.GT, _BINARY),
        (exp.GTE, _BINARY),
        (exp.LT, _BINARY),
        (exp.LTE, _BINARY),
        (exp.Add, _BINARY),
        (exp.Sub, _BINARY),
        (exp.Mul, _BINARY),
        (exp.Div, (*_BINARY, "typed", "safe")),
        (exp.IntDiv, _BINARY),
        (exp.Mod, (*_BINARY, "safe")),
        (exp.Interval, ("this", "unit")),
        (exp.Var, ("this",)),
        (exp.Window, ("this", "partition_by", "order", "spec", "alias", "over")),
        (exp.WindowSpec, ("kind", "start", "start_side", "end", "end_side")),
        (exp.Cast, ("this", "to")),
        (exp.DataType, ("this", "expressions", "nested")),
        (exp.DataTypeParam, ("this",)),
    )
}

_NOTHING: Final[tuple[Any, ...]] = (None, False, "", [])


def written_function(node: exp.Func, sql: str) -> str:
    start, end = node.meta.get("start"), node.meta.get("end")
    if isinstance(start, int) and isinstance(end, int):
        return sql[start : end + 1].upper()
    return str(node.name if isinstance(node, exp.Anonymous) else node.sql_name()).upper()


@dataclass(frozen=True)
class Refused:
    node: exp.Expr
    function: str = ""


@dataclass(frozen=True)
class AllowList:
    functions: frozenset[type[exp.Expr]] = _FUNCTIONS
    named: frozenset[str] = _NAMED
    shapes: Mapping[type[exp.Expr], frozenset[str]] = field(default_factory=lambda: _SHAPES)
    types: frozenset[Any] = _TYPES

    def refused(self, root: exp.Expr, sql: str) -> Iterator[Refused]:
        for node in root.walk():
            kind = type(node)
            if kind in self.shapes:
                if not self._plain(node):
                    yield Refused(node)
            elif isinstance(node, exp.Anonymous):
                name = node.name.upper()
                if name not in self.named and not _is_now(node):
                    yield Refused(node, name)
            elif isinstance(node, NOW_NODES):
                if not _is_now(node):
                    yield Refused(node, written_function(node, sql))
            elif kind not in self.functions:
                name = written_function(node, sql) if isinstance(node, exp.Func) else ""
                yield Refused(node, name)

    def _plain(self, node: exp.Expr) -> bool:
        parts = {k for k, v in node.args.items() if v not in _NOTHING}
        if not parts <= self.shapes[type(node)]:
            return False
        if isinstance(node, exp.Subquery):
            return isinstance(node.this, exp.Query)
        if isinstance(node, exp.Table):
            return isinstance(node.this, exp.Identifier)
        if isinstance(node, exp.DataType):
            return node.this in self.types and not node.args.get("nested")
        return True


def _is_now(node: exp.Expr) -> bool:
    if isinstance(node, exp.Anonymous):
        return node.name.upper() in NOW_NAMES and not node.expressions
    return isinstance(node, NOW_NODES) and node.this is None
