"""读渲染出来的 Nginx 配置，并按它处理一个请求：选 server、选 location、改写、转发头。

只认网关配置里用到的指令，遇到没见过的直接报错：配置里加了新东西，这里要跟着补，不能悄悄放过。
★ 它不是 Nginx：缓冲、TLS 握手、连接这些行为测不到，用例只核对对应的指令写了没有。
"""

from __future__ import annotations

import re
from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import quote, unquote_to_bytes


@dataclass
class Directive:
    name: str
    args: list[str]
    block: list[Directive] = field(default_factory=list)
    lua: str = ""


_SPACE = re.compile(r"(?:\s+|#[^\n]*)*")
_WORD = re.compile(r"(?:[^\s;{}\"'\\]|\\.)(?:[^\s;{\\]|\\.)*")
_ESCAPES = {"n": "\n", "r": "\r", "t": "\t", '"': '"', "'": "'", "\\": "\\"}


class _Parser:
    def __init__(self, text: str) -> None:
        self.text = text
        self.at = 0

    def _skip(self) -> None:
        m = _SPACE.match(self.text, self.at)
        assert m is not None
        self.at = m.end()

    def _quoted(self) -> str:
        end = self.text[self.at]
        self.at += 1
        out = []
        while (c := self.text[self.at]) != end:
            if c == "\\":
                self.at += 1
                following = self.text[self.at]
                c = _ESCAPES.get(
                    following, "\\" + following
                )  # 不认识的转义原样留着（正则里的 \x5c）
            out.append(c)
            self.at += 1
        self.at += 1
        return "".join(out)

    def _lua(self) -> str:
        """from { 到配对的 }：网关的 Lua 块里没有带花括号的字符串。"""
        start, depth = self.at + 1, 0
        while True:
            depth += {"{": 1, "}": -1}.get(self.text[self.at], 0)
            self.at += 1
            if depth == 0:
                return self.text[start : self.at - 1]

    def block(self) -> list[Directive]:
        found: list[Directive] = []
        words: list[str] = []
        while True:
            self._skip()
            if self.at >= len(self.text):
                assert not words, f"配置没写完：{words}"
                return found
            c = self.text[self.at]
            if c == "}":
                self.at += 1
                assert not words, f"少了分号：{words}"
                return found
            if c == ";":
                self.at += 1
                found.append(Directive(words[0], words[1:]))
                words = []
            elif c == "{":
                if words[0].endswith("_by_lua_block"):
                    found.append(Directive(words[0], words[1:], lua=self._lua()))
                else:
                    self.at += 1
                    found.append(Directive(words[0], words[1:], self.block()))
                words = []
            elif c in "\"'":
                words.append(self._quoted())
            else:
                m = _WORD.match(self.text, self.at)
                assert m is not None, self.text[self.at : self.at + 40]
                words.append(m.group())
                self.at = m.end()


def load(path: Path) -> list[Directive]:
    """读一个配置文件，include 就地展开。"""

    def expand(items: list[Directive]) -> Iterator[Directive]:
        for d in items:
            if d.name == "include":
                yield from load(Path(d.args[0]))
            else:
                d.block = list(expand(d.block))
                yield d

    return list(expand(_Parser(path.read_text(encoding="utf-8")).block()))


def first(items: list[Directive], name: str) -> Directive:
    return next(d for d in items if d.name == name)


def every(items: list[Directive], name: str) -> list[Directive]:
    return [d for d in items if d.name == name]


# ─────────────────────────────────────────────── 变量、路径


def expand(text: str, variables: Mapping[str, str]) -> str:
    return re.sub(
        r"\$(?:\{(\w+)\}|(\w+))", lambda m: variables.get(m.group(1) or m.group(2), ""), text
    )


def _regex(pattern: str) -> str:
    return pattern.replace("(?<", "(?P<")


def map_value(directive: Directive, variables: Mapping[str, str]) -> str:
    """map $源 $名 { 默认；字面量；~* 正则 }"""
    source = expand(directive.args[0], variables)
    default = ""
    for case in directive.block:
        if case.name == "default":
            default = case.args[0]
        elif case.name.startswith("~*"):
            if re.search(_regex(case.name[2:]), source, re.IGNORECASE):
                return case.args[0]
        elif case.name == source:
            return case.args[0]
    return default


def normalize(raw_path: str) -> str:
    """$uri：解一次 %XX，合并斜杠，去掉 . 和 .. 。"""
    path = unquote_to_bytes(raw_path).decode("utf-8", "replace")
    parts: list[str] = []
    for part in path.split("/")[1:]:
        if part == "..":
            if parts:
                parts.pop()
        elif part not in ("", "."):
            parts.append(part)
    tail = "/" if parts and re.search(r"/\.{0,2}$", path) else ""
    return "/" + "/".join(parts) + tail


def escape(path: str) -> str:
    return quote(path, safe="/:@!$&'()*+,;=~")


def pick_location(server: list[Directive], uri: str) -> tuple[Directive, dict[str, str]]:
    """Nginx 的规则：= 精确 → 最长前缀（^~ 就此打住）→ 正则按先后 → 回到最长前缀。

    返回选中的 location 和正则的命名分组。"""
    best: Directive | None = None
    best_len, final = -1, False
    regexes = []
    for loc in every(server, "location"):
        modifier, pattern = loc.args if len(loc.args) == 2 else ("", loc.args[0])
        if modifier == "=":
            if uri == pattern:
                return loc, {}
        elif modifier in ("~", "~*"):
            regexes.append((loc, modifier, pattern))
        elif pattern.startswith("@"):
            continue
        else:
            assert modifier in ("", "^~"), loc.args
            if uri.startswith(pattern) and len(pattern) > best_len:
                best, best_len, final = loc, len(pattern), modifier == "^~"
    if not final:
        for loc, modifier, pattern in regexes:
            m = re.search(_regex(pattern), uri, re.IGNORECASE if modifier == "~*" else 0)
            if m:
                return loc, {k: v or "" for k, v in m.groupdict().items()}
    assert best is not None, f"没有 location 接 {uri}"
    return best, {}


def size(text: str) -> int:
    units = {"k": 1024, "m": 1024**2, "g": 1024**3}
    return int(text[:-1]) * units[text[-1]] if text[-1] in units else int(text)
