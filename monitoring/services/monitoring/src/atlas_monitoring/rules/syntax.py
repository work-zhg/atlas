"""触发条件的语法：`model_cost > 8000 and model_calls > 50000`。

    条件  := 且 ("or" 且)*
    且    := 比较 ("and" 比较)*
    比较  := 和 (> | >= | < | <= | == | !=) 和
    和    := 积 (("+" | "-") 积)*
    积    := 项 (("*" | "/") 项)*
    项    := 数字 | "-" 数字 | 列名 | "(" 条件 ")"

★ 出错的话直接显示在输入框下面，所以每一句都说清哪里不对、该怎么写。
★ 每个比较至少有一边用到查出来的列：两边都是数字的比较恒真或恒假，PromQL 也不接受。
"""

from __future__ import annotations

import re
from collections.abc import Callable, Collection, Iterator
from dataclasses import dataclass

__all__ = [
    "Arith",
    "Column",
    "Compare",
    "ExpressionError",
    "Logic",
    "Node",
    "Number",
    "columns_of",
    "constant",
    "parse",
]

MAX_LENGTH = 1000
#: 括号套太多层会把递归解析的栈用完
MAX_DEPTH = 40

_TOKEN = re.compile(r">=|<=|==|!=|[><()+\-*/]|\d+(?:\.\d+)?|[A-Za-z_][A-Za-z0-9_]*|\S")
_COMPARE = frozenset({">", ">=", "<", "<=", "==", "!="})
_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*\Z")
_NUMBER = re.compile(r"\d+(?:\.\d+)?\Z")


class ExpressionError(ValueError):
    """条件写错了。文字给写的人看。"""


@dataclass(frozen=True)
class Number:
    value: float


@dataclass(frozen=True)
class Column:
    name: str


@dataclass(frozen=True)
class Arith:
    op: str
    left: Node
    right: Node


@dataclass(frozen=True)
class Compare:
    op: str
    left: Node
    right: Node


@dataclass(frozen=True)
class Logic:
    op: str
    left: Node
    right: Node


type Node = Number | Column | Arith | Compare | Logic


def columns_of(node: Node) -> Iterator[str]:
    match node:
        case Column(name):
            yield name
        case Arith(_, left, right) | Compare(_, left, right) | Logic(_, left, right):
            yield from columns_of(left)
            yield from columns_of(right)


def constant(node: Node) -> float | None:
    """只由数字组成的算式的值；用到了列的是 None。"""
    match node:
        case Number(value):
            return value
        case Arith(op, left, right):
            a, b = constant(left), constant(right)
            if a is None or b is None:
                return None
            if op == "/":
                return a / b if b else None
            return {"+": a + b, "-": a - b, "*": a * b}[op]
    return None


def parse(source: str, columns: Collection[str]) -> Node:
    """columns：指标里登记为「值」的列。写错了抛 ExpressionError。"""
    if len(source) > MAX_LENGTH:
        raise ExpressionError(f"触发条件最多 {MAX_LENGTH} 个字符")
    return _Parser(_TOKEN.findall(source), frozenset(columns)).run()


class _Parser:
    def __init__(self, tokens: list[str], columns: frozenset[str]) -> None:
        self._tokens = tokens
        self._columns = columns
        self._at = 0
        self._depth = 0

    def run(self) -> Node:
        if not self._tokens:
            raise ExpressionError("请填写触发条件")
        node = self._any()
        left = self._peek()
        if left == "=":
            raise ExpressionError("判断相等请使用 ==")
        if left == ")":
            raise ExpressionError("缺少左括号")
        if left:
            raise ExpressionError(f"「{left}」前缺少运算符，或无法识别")
        if not isinstance(node, Compare | Logic):
            raise ExpressionError("缺少比较，例如 > 8000")
        return node

    def _peek(self) -> str:
        return self._tokens[self._at] if self._at < len(self._tokens) else ""

    def _take(self) -> str:
        token = self._peek()
        self._at += 1
        return token

    # ── 且、或

    def _any(self) -> Node:
        return self._logic("or", lambda: self._logic("and", self._compare))

    def _logic(self, word: str, deeper: Callable[[], Node]) -> Node:
        node = deeper()
        while self._peek().lower() == word:
            self._take()
            node = Logic(word, _condition(node), _condition(deeper()))
        return node

    # ── 比较

    def _compare(self) -> Node:
        left = self._sum()
        if self._peek() not in _COMPARE:
            return left
        op = self._take()
        node = Compare(op, _amount(left), _amount(self._sum()))
        if self._peek() in _COMPARE:
            raise ExpressionError("不支持连续比较，请用 and 连接")
        if not any(columns_of(node)):
            raise ExpressionError("每个比较里至少要用到一个指标")
        return node

    # ── 加减乘除

    def _sum(self) -> Node:
        return self._arith(("+", "-"), lambda: self._arith(("*", "/"), self._atom))

    def _arith(self, ops: tuple[str, ...], deeper: Callable[[], Node]) -> Node:
        node = deeper()
        while self._peek() in ops:
            op = self._take()
            left, right = _amount(node), _amount(deeper())
            if op == "/" and not any(columns_of(right)) and not constant(right):
                raise ExpressionError("不能除以 0")
            node = Arith(op, left, right)
        return node

    def _atom(self) -> Node:
        token = self._take()
        if not token or token.lower() in ("and", "or"):
            raise ExpressionError("条件不完整")
        if token == "(":
            return self._bracket()
        if token == "-" and _NUMBER.match(self._peek()):
            return Number(-float(self._take()))
        if _NUMBER.match(token):
            return Number(float(token))
        if _NAME.match(token):
            if token not in self._columns:
                raise ExpressionError(f"未找到指标「{token}」，请先在指标配置中添加")
            return Column(token)
        if token == "=":
            raise ExpressionError("判断相等请使用 ==")
        if token in _COMPARE or token in ("+", "-", "*", "/", ")"):
            raise ExpressionError(f"「{token}」的位置不正确")
        raise ExpressionError(f"无法识别「{token}」")

    def _bracket(self) -> Node:
        self._depth += 1
        if self._depth > MAX_DEPTH:
            raise ExpressionError("括号套得太多了")
        node = self._any()
        if self._take() != ")":
            raise ExpressionError("缺少右括号")
        self._depth -= 1
        return node


def _condition(node: Node) -> Node:
    if not isinstance(node, Compare | Logic):
        raise ExpressionError("and、or 两侧都要是完整的条件，例如 a > 1 and b > 2")
    return node


def _amount(node: Node) -> Node:
    if isinstance(node, Compare | Logic):
        raise ExpressionError("比较的结果不能再参与计算或比较，多个条件请用 and 或 or 连接")
    return node
