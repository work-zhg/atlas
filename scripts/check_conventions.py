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

服务（services/*/src，同样不含测试、迁移）里，底座已经有的不再自己写一份
    编号用 atlas_base 的 uuid7
    日志由 atlas_servicekit 配；数据库连接用它的 make_engine
    请求的数据库会话写 Depends(get_session, scope="function")：在响应发出之前提交
    配置写进 Settings 类，不直接读环境变量。确实只能读的（别人规定好的名字、只给一条命令用），写明：

        # 读环境变量：OpenTelemetry 规定的名字

智能体的引擎和服务里，模型协议的名字（"anthropic"、"openai"）只写在适配器里（atlas_engine/model/）：
    别处按协议名分支，接第三种协议时就要到处改。要问「认不认识这种协议」用 speaks，
    要区别对待就加一项能力

前端（各应用的 src，不含共享包）
    列表表格用 @atlas/ui 的 DataTable，不直接用 antd 的 Table
    搜索框用 @atlas/ui 的 SearchInput，不直接用 Input.Search
    报错用 @atlas/ui 的 errorText，不直接显示 error.message：服务端出错时要带上能复制的编号
    主题只有 @atlas/ui 一份，应用里不再放 theme 目录
    确认操作用 modal.confirm；Popconfirm 只留给「编辑器里删还没保存的内容」，写明「未保存：…」
    地址里的编号用 @atlas/site 的 usePathParams，不用 Next 的 useParams：线上的页面是构建时生成的，
    那时没有真的编号。写的路由要和文件的位置对得上
    QueryClientProvider 包在 antd 的 App 外面：modal.confirm 的内容渲染在 App 里，
    包反了，确认框里一取数整页就崩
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
ENV_REASON = re.compile(r"读环境变量[：:]\s*\S")

_SKIP_PY = re.compile(
    r"(^|/)(tests|migrations|versions_sql|testing|demo|bench)/|(^|/)conftest\.py$|^scripts/"
)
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


def _callee(call: ast.Call) -> str:
    f = call.func
    if isinstance(f, ast.Attribute):
        return f.attr
    return f.id if isinstance(f, ast.Name) else "?"


def _awaited(nodes: Iterable[ast.AST]) -> Iterator[ast.Call]:
    stack = list(nodes)
    while stack:
        node = stack.pop()
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef | ast.Lambda):
            continue
        if isinstance(node, ast.For):
            stack.append(node.iter)
            continue
        if isinstance(node, ast.Await) and isinstance(node.value, ast.Call):
            yield node.value
        stack.extend(ast.iter_child_nodes(node))


def _bounded(it: ast.expr) -> bool:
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


def _explained(lines: list[str], start: int, end: int, reason: re.Pattern[str] = REASON) -> bool:
    if any(reason.search(line) for line in lines[start - 1 : end]):
        return True
    n = start - 2
    while n >= 0 and lines[n].lstrip().startswith("#"):
        if reason.search(lines[n]):
            return True
        n -= 1
    return False


_SERVICE_SRC = re.compile(r"(^|/)services/[^/]+/src/")
_SHARED_CALLS = {
    "basicConfig": "日志由 atlas_servicekit 配，服务里不自己配",
    "dictConfig": "日志由 atlas_servicekit 配，服务里不自己配",
    "create_async_engine": "数据库连接用 atlas_servicekit 的 make_engine",
}
_READS_ENV = "配置写进 Settings 类，不直接读环境变量；只能读的写明「# 读环境变量：理由」"


_LATE_COMMIT = (
    'Depends(get_session) 要写 scope="function"：不写的话响应发出之后才提交，'
    "提交失败时对方已经收到成功"
)


def _commits_late(call: ast.Call) -> bool:
    if _callee(call) != "Depends" or not call.args:
        return False
    dep = call.args[0]
    name = (
        dep.id if isinstance(dep, ast.Name) else dep.attr if isinstance(dep, ast.Attribute) else ""
    )
    return name == "get_session" and not any(k.arg == "scope" for k in call.keywords)


def _reads_env(node: ast.AST) -> bool:
    names = {"environ", "getenv"}
    if isinstance(node, ast.ImportFrom):
        return node.module == "os" and bool({a.name for a in node.names} & names)
    if not isinstance(node, ast.Attribute) or node.attr not in names:
        return False
    return isinstance(node.value, ast.Name) and node.value.id == "os"


def _rewritten(tree: ast.AST) -> Iterator[tuple[int, int, str]]:
    def visit(node: ast.AST, start: int) -> Iterator[tuple[int, int, str]]:
        if isinstance(node, ast.stmt):
            start = node.lineno
        why = None
        if isinstance(node, ast.FunctionDef) and node.name.lstrip("_") == "uuid7":
            why = "编号用 atlas_base 的 uuid7"
        elif isinstance(node, ast.Call):
            why = _LATE_COMMIT if _commits_late(node) else _SHARED_CALLS.get(_callee(node))
        elif _reads_env(node):
            why = _READS_ENV
        if why:
            yield start, getattr(node, "lineno", start), why
        for child in ast.iter_child_nodes(node):
            yield from visit(child, start)

    yield from visit(tree, 1)


_PROTOCOL_SCOPE = re.compile(r"^agent-platform/(libs/engine|services/agent)/src/")
_ADAPTERS = "/atlas_engine/model/"
_PROTOCOLS = {"anthropic", "openai"}


def _names_protocol(path: str, tree: ast.AST) -> Iterator[str]:
    if not _PROTOCOL_SCOPE.search(path) or _ADAPTERS in path:
        return
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and node.value in _PROTOCOLS:
            yield (
                f"{path}:{node.lineno}: 模型协议的名字「{node.value}」只写在适配器里"
                "（atlas_engine/model/），别处用 speaks 或模型的能力"
            )


def check_python(path: str, source: str) -> list[str]:
    if _SKIP_PY.search(path):
        return []
    lines, tree = source.split("\n"), ast.parse(source)
    out = [
        f"{path}:{loop}: 循环里逐个调用 {calls}（遍历 {it}）：合并成批量，或写明「# 逐个：理由」"
        for start, loop, it, calls in _loops(tree)
        if not _explained(lines, start, loop)
    ]
    if _SERVICE_SRC.search(path):
        out += [
            f"{path}:{line}: {why}"
            for start, line, why in _rewritten(tree)
            if why is not _READS_ENV or not _explained(lines, start, line, ENV_REASON)
        ]
    out += _names_protocol(path, tree)
    return out


_APP_SRC = re.compile(r"(^|/)(web|ops-web(/[a-z]+)?|packages/ops-ui)/src/")
_RAW_ERROR = re.compile(
    r"message\.error\([^;\n]*\b(?:e|err|\w*[eE]rror)(?: as \w+\))?\??\.message\b"
    r"|\{\(?[\w.?]*[eE]rror(?: as \w+\))?\??\.message\}"
)
_ANTD_IMPORT = re.compile(r"import\s*\{([^}]*)\}\s*from\s*['\"]antd['\"]", re.S)


_ROUTE = re.compile(r"\b(usePathParams|dynamicSegment)\(\s*\"([^\"]*)\"")


def _route_of(path: str) -> list[str] | None:
    _, found, inside = path.partition("/src/app/")
    if not found:
        return None
    return [part for part in inside.split("/")[:-1] if not part.startswith("(")]


def _wrong_route(path: str, hook: str, pattern: str) -> bool:
    route, name = _route_of(path), path.rsplit("/", 1)[-1]
    if route is None or name not in ("page.tsx", "layout.tsx"):
        return False
    parts = pattern.split("/")[1:]
    if hook == "dynamicSegment":
        return parts != route
    if name == "layout.tsx":
        parts = parts[: len(route)]
    return len(parts) > len(route) or any(
        not part.startswith("[") and part != at for part, at in zip(parts, route, strict=False)
    )


_WRONG_PROVIDERS = re.compile(r"<AntdApp>\s*(?:<(?!/)[^>]*>\s*)*?<QueryClientProvider\b")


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
    for m in re.finditer(r"\buseParams\b(?=[^;]*from \"next/navigation\")", source):
        report(m.start(), "地址里的编号用 @atlas/site 的 usePathParams，不用 Next 的 useParams")
    for m in _WRONG_PROVIDERS.finditer(source):
        report(m.start(), "QueryClientProvider 要包在 AntdApp 外面，否则确认框里一取数整页就崩")
    for m in _ROUTE.finditer(source):
        if _wrong_route(path, m[1], m[2]):
            report(m.start(), f"{m[1]}({m[2]!r}) 和文件的位置对不上")
    for m in _RAW_ERROR.finditer(source):
        report(m.start(), "报错用 @atlas/ui 的 errorText，不直接显示 error.message")
    lines = source.split("\n")
    for m in re.finditer(r"<Popconfirm\b", source):
        n = source.count("\n", 0, m.start())
        if not any("未保存：" in line for line in lines[max(0, n - 2) : n + 1]):
            report(m.start(), "确认操作用 modal.confirm；用 Popconfirm 要写明「未保存：…」")
    return out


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
