#!/usr/bin/env python3
"""项目约定的检查：ruff、tsc 管不到的几条，进 CI。

    python scripts/check_conventions.py            # 查全仓，有违反就列出来、退出码 1
    python scripts/check_conventions.py 文件…       # 只查这几个

Python（各服务和共享库的源码，不含测试、迁移、demo）
    循环里不许逐个调用：for / 推导式 / gather 里对每个元素 await 一次，数据一多就是一串请求或 SQL。
    能合并就合并成一次批量；确实要一个个来的（各自一个事务、不同的外部目标、对方没有批量接口），
    在循环上面写明：

        # 逐个：各台沙箱各自的 execd，合不成一次
        for sandbox in serving:

    循环的是固定几项（range、字面量、全大写的常量）、分批（_batches）、或循环里只是本地的事
    （to_thread、sleep、关连接）时不用写。

前端（各应用的 src，不含共享包）
    列表表格用 @atlas/ui 的 DataTable，不直接用 antd 的 Table
    搜索框用 @atlas/ui 的 SearchInput，不直接用 Input.Search
    主题只有 @atlas/ui 一份，应用里不再放 theme 目录
    确认操作用 modal.confirm；Popconfirm 只留给「编辑器里删还没保存的内容」，写明「未保存：…」
"""

from __future__ import annotations

import ast
import re
import subprocess
import sys
from collections.abc import Iterable, Iterator
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

REASON = re.compile(r"逐个[：:]\s*\S")

_SKIP_PY = re.compile(
    r"(^|/)(tests|migrations|versions_sql|testing|demo|bench)/|(^|/)conftest\.py$|^scripts/"
)
#: 这些调用不是「再问一次外面」：本地线程、等待、关连接、读已经传上来的文件
_LOCAL_CALLS = {
    "to_thread", "sleep", "shield", "wait", "wait_for", "run_sync",
    "aclose", "close", "disconnect", "stop",
}  # fmt: skip
_BATCHERS = {"range", "_batches", "batches", "batched", "chunks", "_chunks"}


def _files(args: list[str]) -> list[str]:
    if args:
        return [str(Path(a).resolve().relative_to(ROOT)) for a in args]
    out = subprocess.run(
        ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard",
         "*.py", "*.ts", "*.tsx"],
        cwd=ROOT, capture_output=True, text=True, check=True,
    )  # fmt: skip
    return [f for f in out.stdout.split("\0") if f and (ROOT / f).is_file()]


# ───────────────────────────── Python：循环里逐个调用


def _callee(call: ast.Call) -> str:
    f = call.func
    if isinstance(f, ast.Attribute):
        return f.attr
    return f.id if isinstance(f, ast.Name) else "?"


def _awaited(nodes: Iterable[ast.AST]) -> Iterator[ast.Call]:
    """nodes 里直接 await 的调用；里层的函数和里层的循环不算（各查各的）。"""
    stack = list(nodes)
    while stack:
        node = stack.pop()
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef | ast.Lambda):
            continue
        if isinstance(node, ast.For):  # 里层循环自己会被查；它遍历的东西算在外层
            stack.append(node.iter)
            continue
        if isinstance(node, ast.Await) and isinstance(node.value, ast.Call):
            yield node.value
        stack.extend(ast.iter_child_nodes(node))


def _bounded(it: ast.expr) -> bool:
    """循环次数是写死的几次，或者本来就是在分批。"""
    if isinstance(it, ast.Tuple | ast.List | ast.Set):
        return not any(isinstance(e, ast.Starred) for e in it.elts)
    if isinstance(it, ast.Call):
        name = _callee(it)
        if name in _BATCHERS:
            return True
        if name in {"enumerate", "reversed", "sorted", "list", "tuple", "zip"} and it.args:
            return any(_bounded(a) for a in it.args)
        if name in {"items", "values", "keys"} and isinstance(it.func, ast.Attribute):
            return _bounded(it.func.value)
        return False
    name = it.attr if isinstance(it, ast.Attribute) else it.id if isinstance(it, ast.Name) else ""
    return bool(re.fullmatch(r"_?[A-Z][A-Z0-9_]*", name))


def _loops(tree: ast.AST) -> Iterator[tuple[int, int, str, str]]:
    """（语句第一行，循环那一行，遍历什么，逐个调了什么）"""

    def visit(node: ast.AST, start: int) -> Iterator[tuple[int, int, str, str]]:
        if isinstance(node, ast.stmt):
            start = node.lineno
        found: Iterable[ast.Call] = ()
        it: ast.expr | None = None
        if isinstance(node, ast.For):
            it, found = node.iter, _awaited(node.body)
        elif isinstance(node, ast.ListComp | ast.SetComp | ast.GeneratorExp):
            it, found = node.generators[0].iter, _awaited([node.elt])
        elif isinstance(node, ast.DictComp):
            it, found = node.generators[0].iter, _awaited([node.key, node.value])
        elif isinstance(node, ast.Call) and _callee(node) == "gather":
            for arg in node.args:
                if not isinstance(arg, ast.Starred):
                    continue
                comp = arg.value
                if isinstance(comp, ast.GeneratorExp | ast.ListComp):
                    it = comp.generators[0].iter
                    found = [comp.elt] if isinstance(comp.elt, ast.Call) else []
        if it is not None and not _bounded(it):
            calls = sorted({_callee(c) for c in found} - _LOCAL_CALLS)
            if calls:
                yield start, getattr(node, "lineno", start), ast.unparse(it)[:50], "、".join(calls)
        for child in ast.iter_child_nodes(node):
            yield from visit(child, start)

    yield from visit(tree, 1)


def _explained(lines: list[str], start: int, loop: int) -> bool:
    """语句开头到循环那一行之间，或者语句上面紧挨着的注释里，写了「逐个：」。"""
    if any(REASON.search(line) for line in lines[start - 1 : loop]):
        return True
    n = start - 2
    while n >= 0 and lines[n].lstrip().startswith("#"):
        if REASON.search(lines[n]):
            return True
        n -= 1
    return False


def check_python(path: str, source: str) -> list[str]:
    if _SKIP_PY.search(path):
        return []
    lines = source.split("\n")
    return [
        f"{path}:{loop}: 循环里逐个调用 {calls}（遍历 {it}）：合并成批量，或写明「# 逐个：理由」"
        for start, loop, it, calls in _loops(ast.parse(source))
        if not _explained(lines, start, loop)
    ]


# ───────────────────────────── 前端


_APP_SRC = re.compile(r"(^|/)web/src/")
_ANTD_IMPORT = re.compile(r"import\s*\{([^}]*)\}\s*from\s*['\"]antd['\"]", re.S)


def check_web(path: str, source: str) -> list[str]:
    if not _APP_SRC.search(path) or path.endswith(".d.ts"):
        return []
    out = []

    def report(offset: int, why: str) -> None:
        out.append(f"{path}:{source.count(chr(10), 0, offset) + 1}: {why}")

    if "/src/theme/" in path:
        report(0, "主题只有 @atlas/ui 一份，应用里不放 theme 目录")
    for m in _ANTD_IMPORT.finditer(source):
        names = {n.strip().split(" as ")[0].removeprefix("type ").strip()
                 for n in m.group(1).split(",")}  # fmt: skip
        if "Table" in names:
            report(m.start(), "列表表格用 @atlas/ui 的 DataTable，不直接用 antd 的 Table")
    for m in re.finditer(r"<Input\.Search\b", source):
        report(m.start(), "搜索框用 @atlas/ui 的 SearchInput")
    lines = source.split("\n")
    for m in re.finditer(r"<Popconfirm\b", source):
        n = source.count("\n", 0, m.start())
        if not any("未保存：" in line for line in lines[max(0, n - 2) : n + 1]):
            report(m.start(), "确认操作用 modal.confirm；用 Popconfirm 要写明「未保存：…」")
    return out


# ───────────────────────────── 命令行


def check(path: str, source: str) -> list[str]:
    return check_python(path, source) if path.endswith(".py") else check_web(path, source)


def main(args: list[str]) -> int:
    found = [p for f in _files(args) for p in check(f, (ROOT / f).read_text(encoding="utf-8"))]
    print("\n".join(found) if found else "约定检查通过")
    if found:
        print(f"\n{len(found)} 处不符合项目约定（规则见 scripts/check_conventions.py 开头）")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
