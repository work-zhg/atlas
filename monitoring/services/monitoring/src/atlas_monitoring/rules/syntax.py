from __future__ import annotations

import re
from collections.abc import Callable, Collection, Iterator
from dataclasses import dataclass

from ..i18n import t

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
MAX_DEPTH = 40

_TOKEN = re.compile(r">=|<=|==|!=|[><()+\-*/]|\d+(?:\.\d+)?|[A-Za-z_][A-Za-z0-9_]*|\S")
_COMPARE = frozenset({">", ">=", "<", "<=", "==", "!="})
_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*\Z")
_NUMBER = re.compile(r"\d+(?:\.\d+)?\Z")


class ExpressionError(ValueError):
    pass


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
    if len(source) > MAX_LENGTH:
        raise ExpressionError(t("expression.tooLong", count=MAX_LENGTH))
    return _Parser(_TOKEN.findall(source), frozenset(columns)).run()


class _Parser:
    def __init__(self, tokens: list[str], columns: frozenset[str]) -> None:
        self._tokens = tokens
        self._columns = columns
        self._at = 0
        self._depth = 0

    def run(self) -> Node:
        if not self._tokens:
            raise ExpressionError(t("expression.empty"))
        node = self._any()
        left = self._peek()
        if left == "=":
            raise ExpressionError(t("expression.doubleEquals"))
        if left == ")":
            raise ExpressionError(t("expression.noOpening"))
        if left:
            raise ExpressionError(t("expression.noOperator", left=left))
        if not isinstance(node, Compare | Logic):
            raise ExpressionError(t("expression.noComparison"))
        return node

    def _peek(self) -> str:
        return self._tokens[self._at] if self._at < len(self._tokens) else ""

    def _take(self) -> str:
        token = self._peek()
        self._at += 1
        return token

    def _any(self) -> Node:
        return self._logic("or", lambda: self._logic("and", self._compare))

    def _logic(self, word: str, deeper: Callable[[], Node]) -> Node:
        node = deeper()
        while self._peek().lower() == word:
            self._take()
            node = Logic(word, _condition(node), _condition(deeper()))
        return node

    def _compare(self) -> Node:
        left = self._sum()
        if self._peek() not in _COMPARE:
            return left
        op = self._take()
        node = Compare(op, _amount(left), _amount(self._sum()))
        if self._peek() in _COMPARE:
            raise ExpressionError(t("expression.chained"))
        if not any(columns_of(node)):
            raise ExpressionError(t("expression.noValue"))
        return node

    def _sum(self) -> Node:
        return self._arith(("+", "-"), lambda: self._arith(("*", "/"), self._atom))

    def _arith(self, ops: tuple[str, ...], deeper: Callable[[], Node]) -> Node:
        node = deeper()
        while self._peek() in ops:
            op = self._take()
            left, right = _amount(node), _amount(deeper())
            if op == "/" and not any(columns_of(right)) and not constant(right):
                raise ExpressionError(t("expression.divideByZero"))
            node = Arith(op, left, right)
        return node

    def _atom(self) -> Node:
        token = self._take()
        if not token or token.lower() in ("and", "or"):
            raise ExpressionError(t("expression.unfinished"))
        if token == "(":
            return self._bracket()
        if token == "-" and _NUMBER.match(self._peek()):
            return Number(-float(self._take()))
        if _NUMBER.match(token):
            return Number(float(token))
        if _NAME.match(token):
            if token not in self._columns:
                raise ExpressionError(t("expression.noField", token=token))
            return Column(token)
        if token == "=":
            raise ExpressionError(t("expression.doubleEquals"))
        if token in _COMPARE or token in ("+", "-", "*", "/", ")"):
            raise ExpressionError(t("expression.misplaced", token=token))
        raise ExpressionError(t("expression.unknown", token=token))

    def _bracket(self) -> Node:
        self._depth += 1
        if self._depth > MAX_DEPTH:
            raise ExpressionError(t("expression.tooDeep"))
        node = self._any()
        if self._take() != ")":
            raise ExpressionError(t("expression.noClosing"))
        self._depth -= 1
        return node


def _condition(node: Node) -> Node:
    if not isinstance(node, Compare | Logic):
        raise ExpressionError(t("expression.wholeSides"))
    return node


def _amount(node: Node) -> Node:
    if isinstance(node, Compare | Logic):
        raise ExpressionError(t("expression.noMathOnResult"))
    return node
