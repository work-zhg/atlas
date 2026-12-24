"""前端用的接口类型由后端生成：packages/api-types/src/<服务>.d.ts。

    python scripts/api_types.py write [服务 …]    后端的接口、字段改了以后重新生成，和代码一起提交
    python scripts/api_types.py check             CI：生成的文件过期、有接口没写明返回什么，都不过

步骤：

    导出    每个服务 `python -m atlas_<服务> openapi`，不连库、不连 Redis
    检查    每个成功响应都要说清是什么（对象有哪些字段、数组里是什么）；流式、文件接口写
            response_class（StreamingResponse、FileResponse）。两个结构不能同名
    整理    tidy()：只留前端用得上的
    生成    openapi-typescript（packages/api-types 的开发依赖，要先 pnpm install）
"""

from __future__ import annotations

import base64
import json
import os
import subprocess
import sys
import tempfile
from collections.abc import Iterator, Mapping
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / "packages/api-types"

Schema = dict[str, Any]

HEADER = """// 由 scripts/api_types.py 从后端的接口说明生成，不要手改。
// 后端改了接口：uv run python scripts/api_types.py write {service}
"""


def services() -> list[str]:
    found = ROOT.glob("**/services/*/src/atlas_*/__main__.py")
    return sorted(p.parent.name.removeprefix("atlas_") for p in found)


# ───────────────────────────── 导出


def export(names: list[str]) -> dict[str, Schema]:
    with tempfile.TemporaryDirectory() as tmp, ThreadPoolExecutor(4) as pool:
        # 导出接口说明不连库、不解密，但有的服务缺了这几样就不肯启动：给假的
        root_keys = Path(tmp) / "root-keys"
        root_keys.write_text("r1=" + base64.b64encode(bytes(32)).decode())
        env = {
            **os.environ,
            "DATABASE_URL": "postgresql+asyncpg://nobody@localhost/none_test",
            "REDIS_URL": "redis://localhost/0",
            "ATLAS_KMS_ROOT_KEYS_FILE": str(root_keys),
        }
        return dict(zip(names, pool.map(lambda n: _export(n, env), names), strict=True))


#: 返回里有默认值的字段一定会有，请求里可以不给：pydantic 默认两边都写成「可能没有」。
#: 载入服务之前打开它自己的开关（模型建好时就定了，之后改没用），返回里就写成必有。
#: ★ 这个开关把 TypedDict 里声明了「可能没有」（NotRequired、total=False）的也算成必有：那几个
#:   真的可能没有，要按声明的来，所以单独改回去。
_OPENAPI = """
import runpy, sys
from pydantic import BaseModel
from pydantic.json_schema import GenerateJsonSchema

BaseModel.model_config["json_schema_serialization_defaults_required"] = True
by_switch = GenerateJsonSchema.field_is_required

def field_is_required(self, field, total):
    if field["type"] == "typed-dict-field":
        return field.get("required", total)
    return by_switch(self, field, total)

GenerateJsonSchema.field_is_required = field_is_required
service, sys.argv = sys.argv[1], ["", "openapi"]
runpy.run_module(service, run_name="__main__")
"""


def _export(service: str, env: Mapping[str, str]) -> Schema:
    out = subprocess.run(
        [sys.executable, "-c", _OPENAPI, f"atlas_{service}"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        env=env,
    )
    if out.returncode:
        raise SystemExit(f"{service} 导不出接口说明：\n{out.stderr[-2000:]}")
    document: Schema = json.loads(out.stdout)
    return document


# ───────────────────────────── 检查


def undeclared(document: Schema) -> list[str]:
    """没说清返回什么的接口。"""
    return [
        f"{method.upper()} {path}"
        for path, method, operation in _operations(document)
        if any(_vague(schema) for schema in _answers(operation))
    ]


def namesakes(document: Schema) -> list[str]:
    """同名的结构：框架会把模块路径拼进名字里来区分（atlas_x__api__flow__BindIn），前端没法用。"""
    return [name for name in document["components"]["schemas"] if name.startswith("atlas_")]


def _vague(schema: Schema) -> bool:
    """什么都没说，或者只说了「是个对象」「是个数组」。"""
    if "$ref" in schema or "properties" in schema or "enum" in schema or "const" in schema:
        return False
    for union in ("anyOf", "oneOf", "allOf"):
        if union in schema:
            return any(_vague(s) for s in schema[union] if s.get("type") != "null")
    kind = schema.get("type")
    if kind == "array":
        return _vague(schema.get("items", {}))
    if kind == "object":
        values = schema.get("additionalProperties")
        return not isinstance(values, dict) or _vague(values)
    return kind is None


def _operations(document: Schema) -> Iterator[tuple[str, str, Schema]]:
    for path, methods in document["paths"].items():
        for method, operation in methods.items():
            yield path, method, operation


def _answers(operation: Schema) -> list[Schema]:
    """成功时返回的 JSON 是什么形状；没有内容、不是 JSON 的不算。"""
    contents = [
        response.get("content", {}).get("application/json")
        for status, response in operation.get("responses", {}).items()
        if status.startswith("2")
    ]
    return [content["schema"] for content in contents if content is not None]


# ───────────────────────────── 整理


def tidy(document: Schema) -> Schema:
    """接口说明 → 生成类型用的那一份。

    错误响应   去掉：所有接口出错都是同一种格式，前端由 ApiError 接（@atlas/web-core）
    title 等   去掉：框架按名字自动写的，没有信息
    没人用的   去掉错误响应以后，只有它用的结构也去掉
    """
    schemas = _unhyphened(document)
    used: list[Schema] = []
    for _, _, operation in _operations(document):
        for unused in ("operationId", "summary", "tags"):
            operation.pop(unused, None)
        operation["responses"] = {
            status: response
            for status, response in operation["responses"].items()
            if status.startswith("2")
        }
        used.append(operation)
    document["components"] = {
        "schemas": {name: _plain(schemas[name]) for name in sorted(_reachable(schemas, used))}
    }
    document["paths"] = _plain(document["paths"])
    return document


def _unhyphened(document: Schema) -> dict[str, Schema]:
    """一个结构请求和返回都用到、样子又不同时，框架分成 X-Input、X-Output 两个：
    带横线的没法当类型名，换成 XInput、X。"""
    names = {
        name: name.removesuffix("-Output").replace("-Input", "Input")
        for name in document["components"]["schemas"]
    }
    assert len(set(names.values())) == len(names), "有结构自己就叫 XInput，和分出来的重名"

    def renamed(node: Any) -> Any:
        if isinstance(node, dict):
            ref = node.get("$ref")
            if isinstance(ref, str):
                head, name = ref.rsplit("/", 1)
                return {**node, "$ref": f"{head}/{names[name]}"}
            return {k: renamed(v) for k, v in node.items()}
        if isinstance(node, list):
            return [renamed(v) for v in node]
        return node

    document["paths"] = renamed(document["paths"])
    return {names[k]: renamed(v) for k, v in document["components"]["schemas"].items()}


def _refs(node: Any) -> Iterator[str]:
    if isinstance(node, dict):
        if isinstance(ref := node.get("$ref"), str):
            yield ref.rsplit("/", 1)[1]
        for value in node.values():
            yield from _refs(value)
    elif isinstance(node, list):
        for value in node:
            yield from _refs(value)


def _reachable(schemas: Mapping[str, Schema], roots: list[Schema]) -> set[str]:
    found: set[str] = set()
    todo = list(_refs(roots))
    while todo:
        name = todo.pop()
        if name not in found:
            found.add(name)
            todo += _refs(schemas[name])
    return found


def _plain(node: Any, *, fields: bool = False) -> Any:
    """去掉 title、default（字段正好叫这个名字的不动：fields = 这一层的键是字段名）。"""
    if isinstance(node, dict):
        return {
            k: _plain(v, fields=k == "properties" and not fields)
            for k, v in node.items()
            if fields or k not in ("title", "default")
        }
    if isinstance(node, list):
        return [_plain(v) for v in node]
    return node


# ───────────────────────────── 生成


def generate(documents: Mapping[str, Schema], out: Path) -> dict[str, str]:
    """→ {服务: 生成的文件内容}。"""
    tool = PACKAGE / "node_modules/.bin/openapi-typescript"
    if not tool.exists():
        raise SystemExit("没装 openapi-typescript：先在仓库根目录跑 pnpm install")

    def run(service: str) -> str:
        source, target = out / f"{service}.json", out / f"{service}.d.ts"
        source.write_text(json.dumps(tidy(documents[service]), ensure_ascii=False))
        done = subprocess.run(
            [
                str(tool), str(source), "-o", str(target),
                "--root-types", "--root-types-no-schema-prefix", "--root-types-keep-casing",
                "--default-non-nullable", "false",
            ],
            check=False,
            capture_output=True,
            text=True,
        )  # fmt: skip
        if done.returncode:
            raise SystemExit(f"{service} 的类型没生成出来：\n{done.stdout}{done.stderr}")
        body = target.read_text(encoding="utf-8").split("*/\n", 1)[1]
        return HEADER.format(service=service) + body

    with ThreadPoolExecutor(4) as pool:
        return dict(zip(documents, pool.map(run, documents), strict=True))


def main(argv: list[str]) -> int:
    known = services()
    if not argv or argv[0] not in ("check", "write") or not {*argv[1:]} <= {*known}:
        print(__doc__)
        return 2
    documents = export(argv[1:] or known)
    problems = [
        f"{service}：没写明返回什么：{route}"
        for service, document in documents.items()
        for route in undeclared(document)
    ]
    problems += [
        f"{service}：有两个结构同名，给其中一个改名：{name}"
        for service, document in documents.items()
        for name in namesakes(document)
    ]
    with tempfile.TemporaryDirectory() as tmp:
        files = generate(documents, Path(tmp))
    for service, text in files.items():
        path = PACKAGE / f"src/{service}.d.ts"
        if argv[0] == "write":
            path.write_text(text, encoding="utf-8")
        elif not path.exists() or path.read_text(encoding="utf-8") != text:
            problems.append(
                f"{path.relative_to(ROOT)} 过期了：跑 uv run python scripts/api_types.py write"
                f" {service}，和代码一起提交"
            )
    print("\n".join(problems) or f"{len(files)} 个服务的接口都写明了返回什么，前端类型是新的")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
