#!/usr/bin/env python3
"""错误码的检查，进 CI：代码里抛的、登记的、前端判断的，三边一致。

    python scripts/check_errors.py

每个后端服务会回哪些错误码登记在它的 errors.py 的 CATALOG 里（atlas_servicekit.ErrorCatalog）。

    抛了没登记      前端不知道有这个码，接口说明里也没有
    登记了没人抛    删掉
    前端判断的码    哪个服务都没登记：名字写错了，或后端已经改名，那段处理永远走不到

只看代码、不运行。由别处传进来的码（转发另一个服务的）看不出来，那些由单元测试发现：
回了没登记的码，用例失败（infra-platform/testing/unit_env.py）。
"""

from __future__ import annotations

import ast
import re
import subprocess
import sys
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

CODE = re.compile(r"[A-Z][A-Z0-9]*(_[A-Z0-9]+)*")
#: 错误类里写错误码的类属性
_CODE_ATTRS = {"code", "default_code"}
#: 前端：error.code === "X"、e.code !== "X"。failure.code 是一张图、一项结果自己的失败原因，
#: 写在成功的响应里，不是接口的错误码
_COMPARED = re.compile(r"(?<!failure)\.code\s*[!=]==\s*\"([A-Z][A-Z0-9_]+)\"")
#: 前端自己造的，不是服务回的
_MADE_BY_FRONTEND = {"SSE_REJECTED"}

_KIT = Path("infra-platform/libs/servicekit/src/atlas_servicekit/errors.py")
_FORWARDED = Path("infra-platform/libs/ucclient/src/atlas_ucclient/faults.py")


def _tracked(*patterns: str) -> list[Path]:
    out = subprocess.run(
        ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard", *patterns],
        cwd=ROOT, capture_output=True, text=True, check=True,
    )  # fmt: skip
    return [Path(f) for f in out.stdout.split("\0") if f and (ROOT / f).is_file()]


def _name(node: ast.expr) -> str:
    if isinstance(node, ast.Attribute):
        return node.attr
    return node.id if isinstance(node, ast.Name) else ""


def _text(node: ast.AST | None) -> str:
    return node.value if isinstance(node, ast.Constant) and isinstance(node.value, str) else ""


def _keys(tree: ast.Module, variable: str) -> dict[str, int]:
    """模块里叫这个名字的字典（或 ErrorCatalog({...})）写了哪些键：键 → 行号。"""
    for node in tree.body:
        if isinstance(node, ast.Assign):
            target, value = node.targets[0], node.value
        elif isinstance(node, ast.AnnAssign) and node.value is not None:
            target, value = node.target, node.value
        else:
            continue
        if _name(target) != variable:
            continue
        if isinstance(value, ast.Call) and value.args:
            value = value.args[0]
        if isinstance(value, ast.Dict):
            return {_text(k): k.lineno for k in value.keys if k is not None and _text(k)}
    return {}


@dataclass(frozen=True)
class Source:
    path: Path
    tree: ast.Module

    @classmethod
    def read(cls, path: Path) -> Source:
        return cls(path, ast.parse((ROOT / path).read_text(encoding="utf-8")))

    @cached_property
    def classes(self) -> list[ast.ClassDef]:
        return [n for n in ast.walk(self.tree) if isinstance(n, ast.ClassDef)]


def error_classes(sources: list[Source]) -> set[str]:
    """名字：直接或间接继承 Exception 的类。"""
    parents = {c.name: {_name(b) for b in c.bases} for s in sources for c in s.classes}
    known = {"Exception", "RuntimeError", "ValueError", "AppError", "LookupError"}
    while found := {name for name, bases in parents.items() if bases & known} - known:
        known |= found
    return known


def raised(source: Source, errors: set[str]) -> Iterator[tuple[str, int]]:
    """这个文件里写出来的错误码：错误类的属性、造错误时给的参数、直接写的响应体。"""
    for cls in source.classes:
        if cls.name not in errors:
            continue
        for stmt in cls.body:
            if isinstance(stmt, ast.Assign | ast.AnnAssign):
                target = stmt.targets[0] if isinstance(stmt, ast.Assign) else stmt.target
                if _name(target) in _CODE_ATTRS:
                    yield _text(stmt.value), stmt.lineno
    # raise 后面的一律算：类是变量的（raise cls("X", …)）按名字认不出来
    thrown = {id(n.exc) for n in ast.walk(source.tree) if isinstance(n, ast.Raise)}
    for node in ast.walk(source.tree):
        if not isinstance(node, ast.Call):
            continue
        callee = _name(node.func)
        body = isinstance(node.func, ast.Attribute) and _name(node.func.value) == "ErrorBody"
        parent = isinstance(node.func, ast.Attribute) and callee == "__init__"
        known = callee in errors or callee == "ErrorBody" or id(node) in thrown
        if not (known or body or parent):
            continue
        for value in (*node.args[:1], *(k.value for k in node.keywords if k.arg == "code")):
            yield _text(value), value.lineno


@dataclass(frozen=True)
class Service:
    package: str
    catalog: Path
    listed: Mapping[str, int]
    raised: Mapping[str, str]


def services(errors: set[str], sources: list[Source]) -> list[Service]:
    found = []
    for source in sources:
        if source.path.name != "errors.py" or not (listed := _keys(source.tree, "CATALOG")):
            continue
        home = source.path.parent
        codes: dict[str, str] = {}
        for other in sources:
            if not other.path.is_relative_to(home):
                continue
            for code, line in raised(other, errors):
                if CODE.fullmatch(code):
                    codes.setdefault(code, f"{other.path}:{line}")
        found.append(Service(home.name, source.path, listed, codes))
    return found


def _mentions(sources: list[Source]) -> dict[str, set[Path]]:
    """每个词在哪些文件里出现过（不分大小写）：判断登记的码还有没有人用。"""
    out: dict[str, set[Path]] = {}
    for source in sources:
        for node in ast.walk(source.tree):
            if word := _text(node):
                out.setdefault(word.upper(), set()).add(source.path)
    return out


def _kinds(sources: list[Source]) -> set[str]:
    """错误类的 kind（运行事件里用的小写原因）：在请求里抛出来时，换成大写当错误码。"""
    return {
        _text(stmt.value).upper()
        for source in sources
        for cls in source.classes
        for stmt in cls.body
        if isinstance(stmt, ast.Assign) and _name(stmt.targets[0]) == "kind"
    }


def backend_problems(found: list[Service], sources: list[Source], shared: set[str]) -> list[str]:
    """shared：每个服务都能回、不用自己登记的。"""
    out: list[str] = []
    mentions, kinds = _mentions(sources), _kinds(sources)
    for service in found:
        home = service.catalog.parent
        out += [
            f"{where}：错误码 {code} 没有登记在 {service.catalog} 的 CATALOG 里"
            for code, where in sorted(service.raised.items())
            if code not in {*service.listed, *shared}
        ]
        for code, line in service.listed.items():
            elsewhere = any(
                path != service.catalog and (path.is_relative_to(home) or "libs" in path.parts)
                for path in mentions.get(code, ())
            )
            if not elsewhere and code not in {*service.raised, *kinds}:
                out.append(f"{service.catalog}:{line}：登记了错误码 {code}，但没有地方会回它")
    return out


def frontend_problems(files: Mapping[Path, str], known: set[str]) -> list[str]:
    return [
        f"{path}:{text.count(chr(10), 0, match.start()) + 1}：判断的错误码 {match[1]} 没有服务会回"
        for path, text in files.items()
        for match in _COMPARED.finditer(text)
        if match[1] not in known
    ]


def main() -> int:
    python = [
        Source.read(p)
        for p in _tracked("*.py")
        if "src" in p.parts and not {"tests", "migrations"} & set(p.parts)
    ]
    frontend = {
        p: (ROOT / p).read_text(encoding="utf-8")
        for p in _tracked("*.ts", "*.tsx")
        if ".test." not in p.name
    }
    common = _keys(Source.read(_KIT).tree, "_COMMON")
    forwarded = _keys(Source.read(_FORWARDED).tree, "FORWARDED_CODES")
    if not common or not forwarded:
        print(f"没读到公共的错误码：{_KIT} 的 _COMMON、{_FORWARDED} 的 FORWARDED_CODES")
        return 1
    shared = {*common, *forwarded}
    found = services(error_classes(python), python)
    known = shared.union(_MADE_BY_FRONTEND, *(s.listed for s in found))
    problems = backend_problems(found, python, shared) + frontend_problems(frontend, known)
    print("\n".join(problems))
    total = sum(len(s.listed) for s in found)
    print(f"{len(found)} 个服务，登记了 {total} 个错误码；{len(problems)} 处不一致")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
