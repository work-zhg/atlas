#!/usr/bin/env python3
"""C4 图和代码对得上吗，进 CI。

    uv run python scripts/check_c4.py            # 对不上就列出来、退出码 1

图画的是代码应有的样子，所以读的人默认图上的都已经做了。还没做的要标出来，做完了标记要去掉：
    表      在这张表上写 "planned": true
    类      source 写「还没有实现…」
    整张图  description 用「还没有实现…」开头，里面的类和表都不查

表结构，和代码里的 SQLAlchemy 模型比：
    表      代码里有的表都要画；图上的表代码里要有
    列      名字、类型（写数据库里的类型，如 uuid、varchar(64)、timestamptz）、能不能为空
    索引    图上画的，代码里要有（逻辑主键、企业这些单列索引图上可以不画）

代码图上的类、接口、枚举、函数（external 的除外：那是别的图的）：
    名字    这个系统的代码里要有同名的类、函数、常量，或者模块、包、配置文件
    source  这个类在哪个文件：文件要在，而且里面有这个名字
"""

from __future__ import annotations

import importlib
import json
import re
import subprocess
import sys
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from sqlalchemy import Column, MetaData, Table, UniqueConstraint
from sqlalchemy.dialects import postgresql

ROOT = Path(__file__).resolve().parent.parent
DIAGRAMS = ROOT / "c4-model"

_MODEL = re.compile(r'<script[^>]*id="c4-model"[^>]*>\n(.*?)\n</script>', re.S)
#: 声明了表的源码：ORM 模型，或者直接写的 Table(...)
_DECLARES = re.compile(r"^    __tablename__ = |= (?:sa\.)?Table\($", re.M)
#: PostgreSQL 里的通用叫法
_SHORT = {
    "timestamp with time zone": "timestamptz",
    "time without time zone": "time",
    "float": "double precision",
}
_POSTGRES = postgresql.dialect()  # type: ignore[no-untyped-call]

_PLANNED = "还没有实现"
_CODE_KINDS = {"class", "interface", "enum", "function"}
_SHARED = ("infra-platform/libs",)
#: 图的目录 → 这个系统的代码在哪。没列的就是同名目录
_SOURCES = {
    "agent": (
        "agent-platform/services/agent",
        "agent-platform/services/devicegw",
        "agent-platform/libs",
        "agent-platform/pod",
        "agent-platform/device",
        "agent-platform/web",
        "packages",
    ),
    "opscenter": ("opscenter", "packages/ops-ui"),
    "apigateway": ("infra-platform/gateway", "deploy"),
    "infra-platform": ("infra-platform", "agent-platform/services/devicegw", "deploy", "scripts"),
    **{
        name: (f"agent-platform/services/{name}",)
        for name in ("knowledge", "mcpgateway", "memory", "modelgateway", "skill")
    },
}
_CODE_FILES = ("*.py", "*.ts", "*.tsx", "*.lua", "*.sh", "*.yaml", "*.conf", "*.j2")
_NOT_CODE = re.compile(r"(^|/)(tests|migrations|node_modules)/")
_PY_NAME = re.compile(r"^\s*(?:async def|def|class|type)\s+(\w+)|^(\w+)\s*(?::[^=\n]+)?=", re.M)
_TS_NAME = re.compile(r"\b(?:class|interface|type|enum|function|const)\s+(\w+)")
_FILE_IN_TEXT = re.compile(r"[\w./-]*\w\.(?:py|tsx?|lua|sh|yaml|conf)\b")


@dataclass(frozen=True)
class Drawn:
    """图上的一张表。"""

    diagram: str
    name: str
    columns: dict[str, dict[str, Any]]
    indexes: list[dict[str, Any]]
    planned: bool


def models() -> Iterator[tuple[Path, dict[str, Any]]]:
    """每张图和它的数据。整张都还没做的不算。"""
    for path in sorted(DIAGRAMS.rglob("*.html")):
        found = _MODEL.search(path.read_text(encoding="utf-8"))
        if found is None:
            continue
        model = json.loads(found[1])
        if not model.get("description", "").startswith(_PLANNED):
            yield path, model


def drawn_tables() -> Iterator[Drawn]:
    for path, model in models():
        for table in model.get("tables") or []:
            columns = {c["name"]: c for c in table["columns"]}
            yield Drawn(
                diagram=str(path.relative_to(ROOT)),
                name=table["name"],
                columns=columns,
                indexes=table.get("indexes") or [],
                planned=bool(table.get("planned")),
            )


def code_tables() -> dict[str, Table]:
    """各服务、各库的源码里声明的表。"""
    out: dict[str, Table] = {}
    for path in sorted(ROOT.glob("*/**/src/**/*.py")):
        if ".venv" in path.parts or "node_modules" in path.parts:
            continue
        if "migrations" in path.parts or not _DECLARES.search(path.read_text(encoding="utf-8")):
            continue
        parts = path.with_suffix("").parts
        module = importlib.import_module(".".join(parts[parts.index("src") + 1 :]))
        for value in vars(module).values():
            metadata = value if isinstance(value, MetaData) else getattr(value, "metadata", None)
            if isinstance(metadata, MetaData):
                out |= metadata.tables
    return out


def type_name(column: Column[Any]) -> str:
    """数据库里的类型：uuid、varchar(64)、timestamptz、numeric(18,4)。"""
    name = column.type.compile(dialect=_POSTGRES).lower().replace(", ", ",")
    return _SHORT.get(name, name)


def index_columns(table: Table) -> set[tuple[tuple[str, ...], bool]]:
    """这张表的索引、唯一约束：(列, 是否唯一)。列只留名字，不管升降序。"""
    out = {
        (tuple(str(getattr(e, "name", None) or e).split()[0] for e in i.expressions), i.unique)
        for i in table.indexes
    }
    return out | {
        (tuple(c.name for c in u.columns), True)
        for u in table.constraints
        if isinstance(u, UniqueConstraint)
    }


def differences(drawn: Drawn, table: Table) -> Iterator[str]:
    actual = {c.name: c for c in table.columns}
    for name in drawn.columns.keys() - actual.keys():
        yield f"图上的列 {name}，代码里没有"
    for name in [c.name for c in table.columns if c.name not in drawn.columns]:
        yield f"代码里的列 {name}，图上没有"
    for name, column in drawn.columns.items():
        if name not in actual:
            continue
        if column["type"] != type_name(actual[name]):
            yield f"列 {name} 图上是 {column['type']}，代码里是 {type_name(actual[name])}"
        if bool(column.get("nullable")) != bool(actual[name].nullable):
            yield f"列 {name} {'可以' if actual[name].nullable else '不能'}为空，图上写反了"
    declared = index_columns(table)
    for index in drawn.indexes:
        columns = tuple(c.split()[0] for c in index["columns"])
        if (columns, bool(index.get("unique"))) not in declared:
            yield f"图上的索引 {index['name']}（{'、'.join(columns)}），代码里没有"


class Sources:
    """一个系统的代码里有哪些名字。"""

    def __init__(self, names: dict[str, set[str]]) -> None:
        self._names = names
        self._all = set().union(*names.values()) if names else set()

    def has(self, name: str) -> bool:
        """类、函数、常量，或者模块、包、配置文件（atlas_gw.ban、db/tenancy.py 的 tenancy）。"""
        return name in self._all

    def files(self, mentioned: str) -> list[str]:
        """source 里写的文件，写后半截就行。"""
        endings = (f"/{mentioned}", f"/{mentioned}.j2")
        return [f for f in self._names if f"/{f}".endswith(endings)]

    def defines(self, file: str, name: str) -> bool:
        return name in self._names[file]


def _names_in(file: str, text: str) -> set[str]:
    path = Path(file)
    stem = path.name.removesuffix(".j2")
    names = {stem, stem.split(".")[0], f"{path.parent.name}.{stem.split('.')[0]}", *path.parts}
    if path.suffix == ".py":
        names |= {a or b for a, b in _PY_NAME.findall(text)}
    elif path.suffix in {".ts", ".tsx"}:
        names |= set(_TS_NAME.findall(text))
    return names


def code_names() -> dict[str, set[str]]:
    """仓库里每个源码文件定义了哪些名字。"""
    listed = subprocess.run(
        ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard", *_CODE_FILES],
        cwd=ROOT, capture_output=True, text=True, check=True,
    )  # fmt: skip
    return {
        file: _names_in(file, (ROOT / file).read_text(encoding="utf-8"))
        for file in listed.stdout.split("\0")
        if file and not _NOT_CODE.search(file) and (ROOT / file).is_file()
    }


def sources_of(system: str, names: dict[str, set[str]]) -> Sources:
    roots = tuple(f"{r}/" for r in (*_SOURCES.get(system, (system,)), *_SHARED))
    return Sources({f: n for f, n in names.items() if f.startswith(roots)})


def _identifiers(name: str) -> list[str]:
    """元素名里的代码名：「A · B」是两个；带中文的说明不算。"""
    parts = (p.strip() for p in re.split(r"·|、|(?<!\w)/|/(?!\w)", name))
    return [p for p in parts if re.fullmatch(r"[A-Za-z_][\w./-]*", p)]


def element_problems(element: dict[str, Any], code: Sources) -> Iterator[str]:
    names = [n.rsplit("/", 1)[-1] for n in _identifiers(element["name"])]
    source = element.get("source") or ""
    gone = [n for n in names if not code.has(n)]
    if source.startswith(_PLANNED):
        if names and not gone:
            yield f"{element['name']} 代码里已经有了，去掉「{_PLANNED}」"
        return
    for name in gone:
        yield f"{name} 代码里没有：改成代码里的名字；还没做的 source 写「{_PLANNED}…」"
    mentioned = _FILE_IN_TEXT.findall(source)
    if source and names and not mentioned:
        yield f"{element['name']} 的 source 没写在哪个文件：{source}"
    found = [f for m in mentioned for f in code.files(m)]
    for m in mentioned:
        if not code.files(m):
            yield f"{element['name']} 的 source 写的 {m} 不在了"
    if found and names and not gone and not any(code.defines(f, n) for f in found for n in names):
        yield f"{element['name']} 不在 source 写的 {'、'.join(mentioned)} 里"


def main() -> int:
    code = code_tables()
    drawn = list(drawn_tables())
    problems: dict[str, list[str]] = {}
    for table in drawn:
        if table.planned:
            continue
        found = (
            [f"表 {table.name}：{d}" for d in differences(table, code[table.name])]
            if (table.name in code)
            else [f"表 {table.name}：代码里没有"]
        )
        problems.setdefault(table.diagram, []).extend(found)
    missing = sorted(code.keys() - {t.name for t in drawn})
    if missing:
        problems["（哪张图都没画）"] = [f"表 {name}" for name in missing]
    names, checked = code_names(), 0
    systems: dict[str, Sources] = {}
    for path, model in models():
        system = path.relative_to(DIAGRAMS).parts[0]
        sources = systems.setdefault(system, sources_of(system, names))
        for element in model.get("elements") or []:
            if element.get("kind") in _CODE_KINDS and not element.get("external"):
                checked += 1
                problems.setdefault(str(path.relative_to(ROOT)), []).extend(
                    element_problems(element, sources)
                )
    problems = {k: v for k, v in problems.items() if v}
    for where, found in problems.items():
        print(where)
        for line in found:
            print(f"    {line}")
    count = sum(map(len, problems.values()))
    print(f"{count} 处对不上" if count else f"图上的 {len(drawn)} 张表、{checked} 个类和代码一致")
    return 1 if count else 0


if __name__ == "__main__":
    sys.exit(main())
