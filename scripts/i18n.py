#!/usr/bin/env python3

from __future__ import annotations

import argparse
import ast
import json
import re
import subprocess
from collections import defaultdict
from collections.abc import Iterator
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SOURCE = "zh-CN"
LOCALES = ("en-US",)
TERMS = Path("scripts/i18n-terms.json")
FRONTEND_TOOL = Path("scripts/i18n_frontend.mjs")

CHINESE = re.compile(r"[一-鿿]")
KEY = re.compile(r"[a-z][A-Za-z0-9]*(\.[a-z][A-Za-z0-9]*)+")
SLOT = re.compile(r"\{(\w+)\}")
TAG = re.compile(r"</[a-z]\w*>")
FORMS = ("one", "other")
COMMON = "common."
COMMON_HOME = {"python": "atlas_base", "web": "@atlas/web-core"}
_SAID_ALOUD = re.compile(
    r"^(Invalid|NotFound|Conflict|Forbidden|Unauthorized|Unavailable|HTTPException|param)$"
)
_GATEWAY = "atlas_gateway"
_COMMAND_LINE = "__main__.py"


@dataclass(frozen=True)
class Phrase:
    key: str
    slots: frozenset[str]
    counted: bool
    where: str


@dataclass
class Package:
    name: str
    side: str
    locales: Path
    phrases: list[Phrase] = field(default_factory=list)
    wrong: list[str] = field(default_factory=list)

    def words(self, locale: str) -> dict[str, str]:
        file = ROOT / self.locales / f"{locale}.json"
        return dict(json.loads(file.read_text(encoding="utf-8"))) if file.is_file() else {}


def _tracked(*patterns: str) -> list[Path]:
    out = subprocess.run(
        ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard", *patterns],
        cwd=ROOT, capture_output=True, text=True, check=True,
    )  # fmt: skip
    return [Path(f) for f in out.stdout.split("\0") if f and (ROOT / f).is_file()]


def _called(node: ast.expr) -> str:
    if isinstance(node, ast.Attribute):
        return node.attr
    return node.id if isinstance(node, ast.Name) else ""


def _text(node: ast.AST | None) -> str:
    return node.value if isinstance(node, ast.Constant) and isinstance(node.value, str) else ""


def _chinese(node: ast.AST) -> bool:
    if isinstance(node, ast.JoinedStr):
        return any(CHINESE.search(_text(v)) for v in node.values)
    return bool(CHINESE.search(_text(node)))


def _translates(tree: ast.Module) -> bool:
    return any(
        isinstance(n, ast.ImportFrom)
        and (n.module or "").rpartition(".")[2] == "i18n"
        and any(a.name == "t" for a in n.names)
        for n in tree.body
    )


def python_phrases(source: str, where: str) -> tuple[list[Phrase], list[str]]:
    phrases: list[Phrase] = []
    wrong: list[str] = []
    tree = ast.parse(source)
    translates = _translates(tree)
    on_page = not where.endswith(_COMMAND_LINE)
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        name, at = _called(node.func), f"{where}:{node.lineno}"
        if translates and name == "t" and node.args:
            key = _text(node.args[0])
            if KEY.fullmatch(key):
                slots = frozenset(k.arg for k in node.keywords if k.arg)
                phrases.append(Phrase(key, slots, "count" in slots, at))
            else:
                wrong.append(f"{at} t() 的第一个参数要直接写 key（模块.意思）")
        elif on_page and _SAID_ALOUD.match(name):
            given = (*node.args, *(k.value for k in node.keywords))
            if any(_chinese(a) for a in given):
                wrong.append(f"{at} 给用户看的中文要放进词条文件，这里写 t(key)")
    return phrases, wrong


def _python_packages() -> Iterator[Package]:
    files: dict[Path, list[Path]] = defaultdict(list)
    for f in _tracked("*.py"):
        for i, part in enumerate(f.parts):
            if part.startswith("atlas_") and i and f.parts[i - 1] == "src":
                files[Path(*f.parts[: i + 1])].append(f)
                break
    for root, sources in sorted(files.items()):
        if root.name == _GATEWAY:
            continue
        package = Package(root.name, "python", root / "locales")
        for f in sources:
            if "migrations" in f.parts:
                continue
            found, wrong = python_phrases((ROOT / f).read_text(encoding="utf-8"), str(f))
            package.phrases += found
            package.wrong += wrong
        yield package


def _frontend_packages() -> Iterator[Package]:
    if not (ROOT / FRONTEND_TOOL).is_file():
        return
    command = ["node", str(FRONTEND_TOOL)]
    out = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, check=True)
    for one in json.loads(out.stdout):
        package = Package(one["name"], "web", Path(one["dir"]) / "src" / "locales")
        package.phrases = [
            Phrase(p["key"], frozenset(p["slots"]), p["counted"], p["where"])
            for p in one["phrases"]
        ]
        package.wrong = one["wrong"]
        yield package


@cache
def packages() -> tuple[Package, ...]:
    return (*_python_packages(), *_frontend_packages())


def _said(key: str, words: dict[str, str]) -> dict[str, str]:
    forms = {k: words[k] for f in FORMS if (k := f"{key}_{f}") in words}
    return {key: words[key]} if key in words else forms


def _asked(package: Package) -> list[Phrase]:
    home = COMMON_HOME[package.side]
    own = [p for p in package.phrases if package.name == home or not p.key.startswith(COMMON)]
    if package.name == home:
        others = (
            p for q in packages() if q.side == package.side and q is not package for p in q.phrases
        )
        own += [p for p in others if p.key.startswith(COMMON)]
    return own


def _missing(phrase: Phrase, locale: str, words: dict[str, str]) -> bool:
    said = _said(phrase.key, words)
    if phrase.key in said:
        return False
    return not (phrase.counted and locale != SOURCE and len(said) == len(FORMS))


def _wrong_slots(phrase: Phrase, locale: str, words: dict[str, str]) -> Iterator[str]:
    for text in _said(phrase.key, words).values():
        used = set(SLOT.findall(text))
        if phrase.slots and (absent := "、".join(sorted(used - phrase.slots))):
            yield f"{phrase.where} {locale} 的 {phrase.key} 用到了没有给的变量：{absent}"


def _unlike(package: Package, locale: str) -> Iterator[str]:
    source, words = package.words(SOURCE), package.words(locale)
    for key, text in source.items():
        for said in _said(key, words).values():
            if set(SLOT.findall(text)) - {"count"} != set(SLOT.findall(said)) - {"count"}:
                yield f"{package.locales} 两种语言的变量不一样：{key}（{text} / {said}）"
            if sorted(TAG.findall(text)) != sorted(TAG.findall(said)):
                yield f"{package.locales} 两种语言的标签不一样：{key}（{text} / {said}）"


def problems() -> list[str]:
    out: list[str] = []
    for p in packages():
        asked = _asked(p)
        known = {locale: p.words(locale) for locale in (SOURCE, *LOCALES)}
        out += p.wrong
        for locale, words in known.items():
            out += sorted(
                {f"{x.where} {locale} 里没有 {x.key}" for x in asked if _missing(x, locale, words)}
            )
            for x in asked:
                out += _wrong_slots(x, locale, words)
            used = {k for x in asked for k in _said(x.key, words)}
            out += [f"{p.locales}/{locale}.json 没有人用：{k}" for k in words if k not in used]
        for locale in LOCALES:
            out += _unlike(p, locale)
            out += _wrong_terms(p, locale)
    return out


def _wrong_terms(package: Package, locale: str) -> Iterator[str]:
    file = ROOT / TERMS
    banned = json.loads(file.read_text(encoding="utf-8")).get(locale, {}) if file.is_file() else {}
    for key, text in package.words(locale).items():
        for wrong, right in banned.items():
            if re.search(rf"\b{re.escape(wrong)}\b", text, re.IGNORECASE):
                yield f"{package.locales}/{locale}.json 用词要统一成 {right}：{key}（{text}）"


def _before(file: Path, since: str) -> dict[str, str]:
    out = subprocess.run(
        ["git", "show", f"{since}:{file}"], cwd=ROOT, capture_output=True, text=True, check=False
    )
    return dict(json.loads(out.stdout)) if out.returncode == 0 else {}


def left_behind(since: str) -> list[str]:
    out: list[str] = []
    for p in packages():
        now, old = p.words(SOURCE), _before(p.locales / f"{SOURCE}.json", since)
        changed = [k for k, text in now.items() if k in old and old[k] != text]
        for locale in LOCALES if changed else ():
            said, was = p.words(locale), _before(p.locales / f"{locale}.json", since)
            out += [
                f"{p.locales} 中文改了，{locale} 没动，请看一眼：{k}（{now[k]} / {said.get(k)}）"
                for k in changed
                if said.get(k) == was.get(k)
            ]
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="多语言：代码里的 key 和各语言的词条文件对不对得上")
    ap.add_argument("--since", metavar="提交", help="另外列出这个提交以后改了中文、没改译文的")
    args = ap.parse_args(argv)
    found = problems()
    for x in found:
        print(x)
    for x in left_behind(args.since) if args.since else ():
        print(f"提醒：{x}")
    done = [p for p in packages() if p.phrases]
    total = sum(len(p.words(SOURCE)) for p in done)
    print(f"{len(done)} 个包、{total} 句" + (f"，{len(found)} 处不对" if found else "，都对"))
    return 1 if found else 0


if __name__ == "__main__":
    raise SystemExit(main())
