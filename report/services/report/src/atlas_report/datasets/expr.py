from __future__ import annotations

import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Protocol

from ..i18n import t

__all__ = [
    "AGG_FNS",
    "WHOLE",
    "Agg",
    "Bin",
    "Col",
    "ExprError",
    "FieldLike",
    "MetricExpr",
    "Neg",
    "Node",
    "Num",
    "suggest_type",
]

AGG_FNS = ("SUM", "AVG", "COUNT", "MIN", "MAX")


class FieldLike(Protocol):
    @property
    def code(self) -> str: ...

    @property
    def label(self) -> str: ...

    @property
    def kind(self) -> str: ...

    @property
    def db_type(self) -> str: ...


@dataclass(frozen=True)
class Num:
    v: float


@dataclass(frozen=True)
class Col:
    code: str


@dataclass(frozen=True)
class Neg:
    e: Node


@dataclass(frozen=True)
class Bin:
    op: str
    l: Node  # noqa: E741
    r: Node


@dataclass(frozen=True)
class Agg:
    fn: str
    arg: Node | None


Node = Num | Col | Neg | Bin | Agg

_PREC = {"+": 1, "-": 1, "*": 2, "/": 2}


class ExprError(Exception):
    def __init__(self, message: str, pos: int) -> None:
        super().__init__(message)
        self.message = message
        self.pos = pos


@dataclass(frozen=True)
class _Tok:
    t: str
    pos: int
    v: str = ""
    num: float = 0.0


_NUM = re.compile(r"(\d+(\.\d+)?|\.\d+)")
WHOLE = re.compile(r"(tiny|small|medium|big|large)?int(eger|[0-9]+)?\b")
_OPS = {"×": "*", "÷": "/", "（": "(", "）": ")", "−": "-"}


def _is_cjk(ch: str) -> bool:
    return "一" <= ch <= "鿿"


def _is_digit(ch: str) -> bool:
    return "0" <= ch <= "9" or "０" <= ch <= "９"


def _is_ascii_word(ch: str) -> bool:
    return ch.isascii() and (ch.isalnum() or ch == "_")


def _lex(src: str) -> list[_Tok]:
    toks: list[_Tok] = []
    i = 0
    n = len(src)
    while i < n:
        ch = src[i]
        if ch.isspace():
            i += 1
            continue
        if _is_digit(ch) or ch == ".":
            j = i
            while j < n and (_is_digit(src[j]) or src[j] == "."):
                j += 1
            text = src[i:j]
            if not _NUM.fullmatch(text):
                raise ExprError(t("expr.badNumber", text=text), i)
            toks.append(_Tok("num", i, text, float(text)))
            i = j
            continue
        if ch.isascii() and (ch.isalpha() or ch == "_"):
            j = i
            while j < n and _is_ascii_word(src[j]):
                j += 1
            toks.append(_Tok("id", i, src[i:j]))
            i = j
            continue
        if ch in "[【":
            j = next((k for k in range(i + 1, n) if src[k] in "]】"), -1)
            if j < 0:
                raise ExprError(t("expr.noBracket"), i)
            toks.append(_Tok("fld", i, src[i + 1 : j].strip()))
            i = j + 1
            continue
        if _is_cjk(ch):
            j = i
            while j < n and (_is_cjk(src[j]) or _is_ascii_word(src[j])):
                j += 1
            toks.append(_Tok("fld", i, src[i:j]))
            i = j
            continue
        op = _OPS.get(ch, ch)
        if op in "+-*/()":
            toks.append(_Tok(op, i, ch))
            i += 1
            continue
        raise ExprError(t("expr.badChar", ch=ch), i)
    toks.append(_Tok("end", n))
    return toks


class ExprRules:
    def __init__(self, fields: Sequence[FieldLike]) -> None:
        self.fields = list(fields)
        self.by_code = {f.code: f for f in self.fields}
        self.by_label = {f.label: f for f in self.fields}

    def field(self, x: _Tok) -> FieldLike:
        f = self.by_code.get(x.v) or self.by_label.get(x.v)
        if f is None:
            raise ExprError(t("expr.noField", field=x.v), x.pos)
        return f

    def inside_function(self, x: _Tok, in_agg: str | None) -> None:
        f = self.by_code.get(x.v) or self.by_label.get(x.v)
        if f is None:
            if x.t == "fld":
                raise ExprError(t("expr.noField", field=x.v), x.pos)
            raise ExprError(t("expr.unknownWord", word=x.v), x.pos)
        if not in_agg:
            example = f"COUNT(DISTINCT [{f.label}])" if f.kind != "number" else f"SUM([{f.label}])"
            raise ExprError(t("expr.needAggregate", field=f.label, example=example), x.pos)

    def function(self, x: _Tok, in_agg: str | None) -> None:
        fn = x.v.upper()
        if fn not in AGG_FNS:
            raise ExprError(t("expr.badFunction", word=x.v, functions=list(AGG_FNS)), x.pos)
        if in_agg:
            raise ExprError(t("expr.nested", outer=in_agg, inner=fn), x.pos)

    def aggregated(self, count: int) -> None:
        if not count:
            raise ExprError(t("expr.noAggregate"), 0)

    def empty(self, fn: str, pos: int) -> ExprError:
        first = next((f.label for f in self.fields if f.kind == "number"), t("expr.field"))
        return ExprError(t("expr.fieldMissing", fn=fn, field=first), pos)

    def check(self, fn: str, arg: Node, pos: int) -> list[str]:
        if fn != "COUNT":
            self.numeric(arg, fn, pos)
        if fn not in ("AVG", "SUM") or not _has_div(arg):
            return []
        if fn == "AVG":
            return [t("expr.averageOfRatio")]
        return [t("expr.sumOfRatio")]

    def numeric(self, node: Node | None, fn: str, pos: int) -> None:
        if node is None:
            return
        if isinstance(node, Col):
            f = self.by_code[node.code]
            if f.kind != "number":
                if f.kind == "dimension":
                    raise ExprError(t("expr.useCountDistinct", field=f.label, fn=fn), pos)
                raise ExprError(t("expr.notNumber", field=f.label, fn=fn), pos)
        elif isinstance(node, Bin):
            self.numeric(node.l, fn, pos)
            self.numeric(node.r, fn, pos)
        elif isinstance(node, Neg):
            self.numeric(node.e, fn, pos)


class _Parser:
    def __init__(self, src: str, fields: Sequence[FieldLike]) -> None:
        self.toks = _lex(src)
        self.k = 0
        self.rules = ExprRules(fields)
        self.in_agg: str | None = None
        self.n_agg = 0
        self.cols: list[str] = []
        self.warns: list[str] = []

    def peek(self, ahead: int = 0) -> _Tok:
        return self.toks[min(self.k + ahead, len(self.toks) - 1)]

    def take(self, kind: str | None = None) -> _Tok:
        x = self.peek()
        if kind == ")" and x.t != kind:
            raise ExprError(t("expr.noClosing"), x.pos)
        if kind and x.t != kind:
            raise ExprError(t("expr.expected", mark=kind), x.pos)
        self.k += 1
        return x

    def col(self, x: _Tok) -> Col:
        f = self.rules.field(x)
        if f.code not in self.cols:
            self.cols.append(f.code)
        return Col(f.code)

    def parse(self) -> Node:
        ast = self.expr()
        x = self.peek()
        if x.t != "end":
            raise ExprError(t("expr.noOperator", word=x.v), x.pos)
        self.rules.aggregated(self.n_agg)
        return ast

    def expr(self) -> Node:
        left = self.term()
        while self.peek().t in ("+", "-"):
            op = self.take().t
            left = Bin(op, left, self.term())
        return left

    def term(self) -> Node:
        left = self.unary()
        while self.peek().t in ("*", "/"):
            op = self.take().t
            left = Bin(op, left, self.unary())
        return left

    def unary(self) -> Node:
        if self.peek().t == "-":
            self.take()
            return Neg(self.unary())
        return self.prim()

    def prim(self) -> Node:
        x = self.peek()
        if x.t == "num":
            self.take()
            return Num(x.num)
        if x.t == "(":
            self.take()
            e = self.expr()
            self.take(")")
            return e
        if x.t == "id" and self.peek(1).t == "(":
            return self.agg(x)
        if x.t in ("id", "fld"):
            upper = x.v.upper()
            if x.t == "id" and upper == "DISTINCT":
                raise ExprError(t("expr.distinctOnlyCount"), x.pos)
            if x.t == "id" and upper in AGG_FNS:
                raise ExprError(t("expr.noParenthesis", fn=upper), x.pos)
            self.rules.inside_function(x, self.in_agg)
            self.take()
            return self.col(x)
        raise ExprError(
            t("expr.incomplete") if x.t == "end" else t("expr.notAllowed", word=x.v), x.pos
        )

    def agg(self, x: _Tok) -> Node:
        fn = x.v.upper()
        self.rules.function(x, self.in_agg)
        self.take()
        self.take("(")
        self.n_agg += 1
        if fn == "COUNT" and self.peek().t == "*":
            self.take()
            self.take(")")
            return Agg("COUNT", None)
        if fn == "COUNT" and self.peek().t == "id" and self.peek().v.upper() == "DISTINCT":
            self.take()
            target = self.peek()
            if target.t not in ("id", "fld"):
                raise ExprError(t("expr.distinctNoField"), target.pos)
            self.take()
            c = self.col(target)
            self.take(")")
            return Agg("COUNTD", c)
        if self.peek().t == ")":
            raise self.rules.empty(fn, self.peek().pos)
        self.in_agg = fn
        arg = self.expr()
        self.in_agg = None
        self.take(")")
        self.warns += self.rules.check(fn, arg, x.pos)
        return Agg(fn, arg)


def _has_div(n: Node | None) -> bool:
    if isinstance(n, Bin):
        return n.op == "/" or _has_div(n.l) or _has_div(n.r)
    if isinstance(n, Neg):
        return _has_div(n.e)
    if isinstance(n, Agg):
        return _has_div(n.arg)
    return False


def _text(n: Node | None, name: Callable[[str], str], pp: int = 0, right: bool = False) -> str:
    if n is None:
        return "*"
    if isinstance(n, Num):
        return str(int(n.v)) if n.v.is_integer() else repr(n.v)
    if isinstance(n, Col):
        return name(n.code)
    if isinstance(n, Neg):
        return f"-{_text(n.e, name, 3)}"
    if isinstance(n, Agg):
        if n.fn == "COUNTD":
            return f"COUNT(DISTINCT {_text(n.arg, name)})"
        return f"{n.fn}({_text(n.arg, name)})"
    p = _PREC[n.op]
    s = f"{_text(n.l, name, p)} {n.op} {_text(n.r, name, p, True)}"
    return f"({s})" if p < pp or (right and p == pp) else s


def _cols(n: Node | None, acc: list[str]) -> list[str]:
    if isinstance(n, Col):
        if n.code not in acc:
            acc.append(n.code)
    elif isinstance(n, Bin):
        _cols(n.l, acc)
        _cols(n.r, acc)
    elif isinstance(n, Neg):
        _cols(n.e, acc)
    elif isinstance(n, Agg):
        _cols(n.arg, acc)
    return acc


def _aggs(n: Node | None, acc: list[Agg]) -> list[Agg]:
    if isinstance(n, Agg):
        acc.append(n)
    elif isinstance(n, Bin):
        _aggs(n.l, acc)
        _aggs(n.r, acc)
    elif isinstance(n, Neg):
        _aggs(n.e, acc)
    return acc


@dataclass(frozen=True)
class MetricExpr:
    ast: Node
    cols: tuple[str, ...]
    warnings: tuple[str, ...] = ()

    @classmethod
    def parse(cls, text: str | None, fields: Sequence[FieldLike]) -> MetricExpr:
        if not text or not str(text).strip():
            raise ExprError(t("expr.empty"), 0)
        p = _Parser(str(text), fields)
        ast = p.parse()
        return cls(ast=ast, cols=tuple(p.cols), warnings=tuple(p.warns))

    def text(self) -> str:
        return _text(self.ast, lambda c: c)

    def display(self, labels: dict[str, str]) -> str:
        return _text(self.ast, lambda c: f"[{labels.get(c, c)}]")

    @property
    def is_ratio(self) -> bool:
        return isinstance(self.ast, Bin) and self.ast.op == "/"

    def aggs(self) -> list[Agg]:
        return _aggs(self.ast, [])


def suggest_type(expr: MetricExpr, value: float | None, fields: Sequence[FieldLike]) -> str:
    if expr.is_ratio and value is not None and abs(value) <= 1:
        return "percent"
    if _has_div(expr.ast):
        return "decimal"
    types = {f.code: f.db_type.lower() for f in fields}

    def int_col(code: str) -> bool:
        return WHOLE.match(types.get(code, "")) is not None

    def whole(a: Agg) -> bool:
        if a.fn in ("COUNT", "COUNTD"):
            return True
        return a.fn != "AVG" and all(int_col(c) for c in _cols(a.arg, []))

    return "integer" if all(whole(a) for a in expr.aggs()) else "decimal"
