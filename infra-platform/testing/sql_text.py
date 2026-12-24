"""模型里用文本写的条件、索引表达式（CheckConstraint("…")、postgresql_where=text("…")）→ 一行的值。

只认这些写法：and / or / not、比较、in、between、is [not] null、coalesce、position、类型转换。
空值照 SQL 的三值逻辑算。认不出来的抛 NotImplementedError，不猜。
"""

from __future__ import annotations

import operator
import re
from collections.abc import Callable
from functools import cache, partial
from typing import Any
from uuid import UUID

__all__ = ["compile_text"]

type Row = dict[str, Any]
type Value = Callable[[Row], Any]

_TOKEN = re.compile(r"\s*(?:(\d+)|'((?:[^']|'')*)'|(\w+)|(::|<>|!=|<=|>=|[-+*/=<>(),]))")
_OPS = {
    "=": operator.eq,
    "<>": operator.ne,
    "!=": operator.ne,
    "<": operator.lt,
    "<=": operator.le,
    ">": operator.gt,
    ">=": operator.ge,
}


@cache
def compile_text(source: str) -> Value:
    parser = _Parser(source)
    value = parser.any_of()
    if parser.i != len(parser.tokens):
        raise NotImplementedError(f"文本表达式：{source}")
    return value


def _all(values: list[Any]) -> Any:
    return False if False in values else None if None in values else True


def _as_uuid(value: Value, row: Row) -> Any:
    v = value(row)
    return None if v is None else UUID(str(v))


def _constant(value: Any, _row: Row) -> Any:
    return value


def _not(value: Any) -> Any:
    return None if value is None else not value


class _Parser:
    def __init__(self, source: str) -> None:
        self.source = source
        self.tokens: list[tuple[str, str]] = []
        self.i = at = 0
        text = source.strip()
        while at < len(text):
            m = _TOKEN.match(text, at)
            if m is None:
                raise NotImplementedError(f"文本表达式：{source}")
            at = m.end()
            kind = ("number", "string", "word", "sign")[(m.lastindex or 1) - 1]
            self.tokens.append((kind, m.group(m.lastindex or 1)))

    def accept(self, *words: str) -> bool:
        """接下来正好是这几个词就吃掉。"""
        got = self.tokens[self.i : self.i + len(words)]
        if [t.upper() for k, t in got if k != "string"] != list(words):
            return False
        self.i += len(words)
        return True

    def expect(self, word: str) -> None:
        if not self.accept(word):
            raise NotImplementedError(f"文本表达式：{self.source}（少了 {word}）")

    def any_of(self) -> Value:
        parts = [self.all_of()]
        while self.accept("OR"):
            parts.append(self.all_of())
        if len(parts) == 1:
            return parts[0]
        return lambda r: _not(_all([_not(p(r)) for p in parts]))

    def all_of(self) -> Value:
        parts = [self.negated()]
        while self.accept("AND"):
            parts.append(self.negated())
        return parts[0] if len(parts) == 1 else lambda r: _all([p(r) for p in parts])

    def negated(self) -> Value:
        if self.accept("NOT"):
            inner = self.negated()
            return lambda r: _not(inner(r))
        return self.compared()

    def compared(self) -> Value:
        left = self.atom()
        if self.accept("IS", "NOT", "NULL"):
            return lambda r: left(r) is not None
        if self.accept("IS", "NULL"):
            return lambda r: left(r) is None
        if self.accept("BETWEEN"):
            low = self.atom()
            self.expect("AND")
            high = self.atom()
            return lambda r: None if left(r) is None else low(r) <= left(r) <= high(r)
        outside = self.accept("NOT", "IN")
        if outside or self.accept("IN"):
            members = self.arguments()
            return lambda r: (
                None if left(r) is None else (left(r) in [m(r) for m in members]) != outside
            )
        for sign, op in _OPS.items():
            if self.accept(sign):
                right = self.atom()
                return lambda r: (
                    None if left(r) is None or right(r) is None else op(left(r), right(r))
                )
        return left

    def arguments(self) -> list[Value]:
        self.expect("(")
        out = [self.any_of()]
        while self.accept(","):
            out.append(self.any_of())
        self.expect(")")
        return out

    def atom(self) -> Value:
        value = self.plain()
        while self.accept("::"):
            _, kind = self.tokens[self.i]
            self.i += 1
            if kind == "uuid":
                value = partial(_as_uuid, value)
        return value

    def plain(self) -> Value:
        if self.accept("("):
            inner = self.any_of()
            self.expect(")")
            return inner
        if self.i >= len(self.tokens):
            raise NotImplementedError(f"文本表达式：{self.source}")
        kind, text = self.tokens[self.i]
        self.i += 1
        if kind == "string":
            return partial(_constant, text.replace("''", "'"))
        if kind == "number":
            return partial(_constant, int(text))
        if kind == "sign":
            raise NotImplementedError(f"文本表达式：{self.source}")
        word = text.lower()
        if word in ("true", "false", "null"):
            return partial(_constant, {"true": True, "false": False}.get(word))
        if word == "coalesce":
            args = self.arguments()
            return lambda r: next((v for a in args if (v := a(r)) is not None), None)
        if word == "position":
            self.expect("(")
            part = self.atom()
            self.expect("IN")
            whole = self.atom()
            self.expect(")")
            return lambda r: None if whole(r) is None else whole(r).find(part(r)) + 1
        return lambda r: r[text]
