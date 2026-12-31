from __future__ import annotations

import re
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass
from enum import StrEnum

from ..i18n import t

__all__ = [
    "Arith",
    "Column",
    "ColumnKind",
    "Compare",
    "ExpressionError",
    "Logic",
    "Node",
    "Number",
    "Text",
    "columns_of",
    "constant",
    "parse",
]

MAX_LENGTH = 1000
MAX_DEPTH = 40

_TOKEN = re.compile(
    r"""'(?:[^']|'')*'|"[^"]*"|>=|<=|==|!=|[><()+\-*/]|\d+(?:\.\d+)?|[^\W\d]\w*|\S"""
)
_COMPARE = frozenset({">", ">=", "<", "<=", "==", "!="})
_EQUALITY = frozenset({"==", "!="})
_NAME = re.compile(r"[^\W\d]\w*\Z")
_QUOTED = re.compile(r"""'.*'\Z|".*"\Z""", re.DOTALL)
_NUMBER = re.compile(r"\d+(?:\.\d+)?\Z")


class ExpressionError(ValueError):
    pass


class ColumnKind(StrEnum):
    TEXT = "text"
    NUMBER = "number"


@dataclass(frozen=True)
class Number:
    value: float


@dataclass(frozen=True)
class Text:
    value: str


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


type Node = Number | Text | Column | Arith | Compare | Logic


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


def parse(source: str, columns: Mapping[str, ColumnKind] | None = None) -> Node:
    if len(source) > MAX_LENGTH:
        raise ExpressionError(t("expression.tooLong", count=MAX_LENGTH))
    return _Parser(_TOKEN.findall(source), columns).run()


class _Parser:
    def __init__(self, tokens: list[str], columns: Mapping[str, ColumnKind] | None) -> None:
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
        right = self._sum()
        node = self._comparison(op, left, right)
        if self._peek() in _COMPARE:
            raise ExpressionError(t("expression.chained"))
        if not any(columns_of(node)):
            raise ExpressionError(t("expression.noValue"))
        return node

    def _comparison(self, op: str, left: Node, right: Node) -> Compare:
        texts = [self._is_text(side) for side in (left, right)]
        if not any(texts):
            return Compare(op, self._amount(left), self._amount(right))
        if op not in _EQUALITY:
            raise ExpressionError(t("expression.textEqualsOnly"))
        for side, text in zip((left, right), texts, strict=True):
            if not text and self._is_number(side):
                raise ExpressionError(t("expression.textWithNumber"))
        if all(isinstance(side, Column) for side in (left, right)):
            raise ExpressionError(t("expression.textWithText"))
        return Compare(op, left, right)

    def _is_text(self, node: Node) -> bool:
        if isinstance(node, Column):
            return (self._columns or {}).get(node.name) is ColumnKind.TEXT
        return isinstance(node, Text)

    def _is_number(self, node: Node) -> bool:
        if isinstance(node, Column):
            return (self._columns or {}).get(node.name) is ColumnKind.NUMBER
        return True

    def _amount(self, node: Node) -> Node:
        if isinstance(node, Compare | Logic):
            raise ExpressionError(t("expression.noMathOnResult"))
        if self._is_text(node):
            raise ExpressionError(t("expression.textNoMath"))
        return node

    def _sum(self) -> Node:
        return self._arith(("+", "-"), lambda: self._arith(("*", "/"), self._atom))

    def _arith(self, ops: tuple[str, ...], deeper: Callable[[], Node]) -> Node:
        node = deeper()
        while self._peek() in ops:
            op = self._take()
            left, right = self._amount(node), self._amount(deeper())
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
        if _QUOTED.match(token):
            return Text(_unquoted(token))
        if _NAME.match(token):
            if self._columns is not None and token not in self._columns:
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


def _unquoted(token: str) -> str:
    return token[1:-1].replace("''", "'") if token[0] == "'" else token[1:-1]
