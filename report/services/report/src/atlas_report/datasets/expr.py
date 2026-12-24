"""MetricExpr、ExprRules：指标表达式（c4-model/report/code-datasets.html）。

表达式是「函数 + 字段」，函数之间可以加减乘除：SUM([毛利]) / SUM([销售额])。

    规矩   只认 SUM、AVG、MIN、MAX、COUNT 五个函数；字段必须放在函数里，函数里不能再套函数；
           只认本数据集的字段（隐藏的也认）；SUM / AVG / MIN / MAX 只收数值字段（函数里可以四则），
           COUNT(*)、COUNT(字段)、COUNT(DISTINCT 字段) 收任何字段；AVG(a / b) 只提醒不拦
    存     库里存文本，字段写编码（gross_profit）；改显示名不影响
    用     每次用时解析成语法树；取数领域只从语法树生成 SQL，写的文字从不原样进查询

和界面上的编辑器（report/web 的 expr.ts）同一套规则、同样的报错文字：两边都跑
report/testdata/expr-cases.json，改规则先改那里。
"""

from __future__ import annotations

import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Protocol

__all__ = [
    "AGG_FNS",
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

AGG_FNS = {"SUM": "求和", "AVG": "平均", "COUNT": "计数", "MIN": "取最小", "MAX": "取最大"}


class FieldLike(Protocol):
    @property
    def code(self) -> str: ...

    @property
    def label(self) -> str: ...

    #: time / dimension / number
    @property
    def kind(self) -> str: ...

    @property
    def db_type(self) -> str: ...


# ── 语法树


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
    #: SUM、AVG、MIN、MAX、COUNT、COUNTD（COUNT DISTINCT）
    fn: str
    #: COUNT(*) 时为空
    arg: Node | None


Node = Num | Col | Neg | Bin | Agg

_PREC = {"+": 1, "-": 1, "*": 2, "/": 2}


class ExprError(Exception):
    """写错了：位置和一句话说明。"""

    def __init__(self, message: str, pos: int) -> None:
        super().__init__(message)
        self.message = message
        self.pos = pos


# ── 词法


@dataclass(frozen=True)
class _Tok:
    t: str
    pos: int
    v: str = ""
    num: float = 0.0


_NUM = re.compile(r"(\d+(\.\d+)?|\.\d+)")
_OPS = {"×": "*", "÷": "/", "（": "(", "）": ")", "−": "-"}


def _is_cjk(ch: str) -> bool:
    return "一" <= ch <= "鿿"


def _is_digit(ch: str) -> bool:
    """中文输入法打出来的全角数字也认；² 这类不认（str.isdigit 会认）。"""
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
                raise ExprError(f"数字「{text}」写得不对", i)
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
                raise ExprError("字段少了右方括号「]」", i)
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
        raise ExprError(f"不认识「{ch}」：只能写 [字段]、数字、函数、+ − × ÷ 和括号", i)
    toks.append(_Tok("end", n))
    return toks


# ── 语法


class ExprRules:
    """表达式的规矩：保证它永远是「一组行聚合出来的一个数」。

    边解析边核对，错误才指得到具体位置；语法（括号、运算符）归解析器，这里只管能不能这么用。
    """

    def __init__(self, fields: Sequence[FieldLike]) -> None:
        self.fields = list(fields)
        self.by_code = {f.code: f for f in self.fields}
        self.by_label = {f.label: f for f in self.fields}

    def field(self, x: _Tok) -> FieldLike:
        """只认本数据集的字段，写编码、写显示名都行。"""
        f = self.by_code.get(x.v) or self.by_label.get(x.v)
        if f is None:
            raise ExprError(f"数据集里没有字段「{x.v}」", x.pos)
        return f

    def inside_function(self, x: _Tok, in_agg: str | None) -> None:
        """字段必须写在函数里。"""
        f = self.by_code.get(x.v) or self.by_label.get(x.v)
        if f is None:
            msg = (
                f"数据集里没有字段「{x.v}」"
                if x.t == "fld"
                else f"不认识「{x.v}」：不是函数，也不是这个数据集的字段"
            )
            raise ExprError(msg, x.pos)
        if not in_agg:
            example = f"COUNT(DISTINCT [{f.label}])" if f.kind != "number" else f"SUM([{f.label}])"
            raise ExprError(
                f"[{f.label}] 要放进函数里，比如 {example}：指标是一组行聚合出来的一个数", x.pos
            )

    def function(self, x: _Tok, in_agg: str | None) -> None:
        """只有这五个函数，不能嵌套。"""
        fn = x.v.upper()
        if fn not in AGG_FNS:
            raise ExprError(f"不支持函数「{x.v}」，能用：{'、'.join(AGG_FNS)}", x.pos)
        if in_agg:
            raise ExprError(f"函数里不能再套函数（{in_agg}(…) 里出现了 {fn}）", x.pos)

    def aggregated(self, count: int) -> None:
        if not count:
            raise ExprError("至少要有一个函数，比如 SUM([销售额])", 0)

    def empty(self, fn: str, pos: int) -> ExprError:
        first = next((f.label for f in self.fields if f.kind == "number"), "字段")
        return ExprError(f"{fn}( ) 里要写字段，比如 {fn}([{first}])", pos)

    def check(self, fn: str, arg: Node, pos: int) -> list[str]:
        """函数的参数：SUM / AVG / MIN / MAX 只收数值；平均、相加比率只提醒，不拦。"""
        if fn != "COUNT":
            self.numeric(arg, fn, pos)
        if fn not in ("AVG", "SUM") or not _has_div(arg):
            return []
        verb = "平均" if fn == "AVG" else "相加"
        return [
            f"{fn}( … / … ) 会先算出每一行的比率再{verb}，卖得多的行和卖得少的行一样重。"
            "比率一般写成 SUM([分子]) / SUM([分母])。"
        ]

    def numeric(self, node: Node | None, fn: str, pos: int) -> None:
        if node is None:
            return
        if isinstance(node, Col):
            f = self.by_code[node.code]
            if f.kind != "number":
                hint = (
                    f"；要数有几个不同的值，用 COUNT(DISTINCT [{f.label}])"
                    if f.kind == "dimension"
                    else ""
                )
                raise ExprError(f"[{f.label}] 不是数值，不能{AGG_FNS[fn]}{hint}", pos)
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

    def take(self, t: str | None = None) -> _Tok:
        x = self.peek()
        if t and x.t != t:
            msg = "少了右括号「)」" if t == ")" else f"这里应该是「{t}」"
            raise ExprError(msg, x.pos)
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
            raise ExprError(f"「{x.v}」前面少了运算符（+ − × ÷）", x.pos)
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
                raise ExprError("DISTINCT 只能写在 COUNT( ) 里", x.pos)
            if x.t == "id" and upper in AGG_FNS:
                raise ExprError(f"{upper} 后面要跟括号，比如 {upper}([字段])", x.pos)
            self.rules.inside_function(x, self.in_agg)
            self.take()
            return self.col(x)
        raise ExprError("表达式没写完" if x.t == "end" else f"这里不该是「{x.v}」", x.pos)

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
            t = self.peek()
            if t.t not in ("id", "fld"):
                raise ExprError("DISTINCT 后面要写字段", t.pos)
            self.take()
            c = self.col(t)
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
    """表达式解析出的语法树，以及用到的字段、提醒。"""

    ast: Node
    cols: tuple[str, ...]
    warnings: tuple[str, ...] = ()

    @classmethod
    def parse(cls, text: str | None, fields: Sequence[FieldLike]) -> MetricExpr:
        """写错了抛 ExprError（位置 + 说明）。字段写显示名或编码都认。"""
        if not text or not str(text).strip():
            raise ExprError("还没写表达式", 0)
        p = _Parser(str(text), fields)
        ast = p.parse()
        return cls(ast=ast, cols=tuple(p.cols), warnings=tuple(p.warns))

    def text(self) -> str:
        """存进库的写法：字段写编码。"""
        return _text(self.ast, lambda c: c)

    def display(self, labels: dict[str, str]) -> str:
        """给人看的写法：字段写成 [显示名]。"""
        return _text(self.ast, lambda c: f"[{labels.get(c, c)}]")

    @property
    def is_ratio(self) -> bool:
        return isinstance(self.ast, Bin) and self.ast.op == "/"

    def aggs(self) -> list[Agg]:
        return _aggs(self.ast, [])


def suggest_type(expr: MetricExpr, value: float | None, fields: Sequence[FieldLike]) -> str:
    """按表达式和算出来的值推荐数据类型：比率且不超过 1 → percent；只计数、或整数列求和 / 最大最小
    → integer；其他 → decimal。"""
    if expr.is_ratio and value is not None and abs(value) <= 1:
        return "percent"
    if _has_div(expr.ast):
        return "decimal"
    types = {f.code: f.db_type.lower() for f in fields}

    def int_col(code: str) -> bool:
        return "int" in types.get(code, "")

    def whole(a: Agg) -> bool:
        if a.fn in ("COUNT", "COUNTD"):
            return True
        return a.fn != "AVG" and all(int_col(c) for c in _cols(a.arg, []))

    return "integer" if all(whole(a) for a in expr.aggs()) else "decimal"
