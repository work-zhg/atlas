"""只许变好的检查：老问题先记个数，合并时不许比记的多。

    python scripts/ratchet.py check types routes     类型错误、没写明返回什么的接口（各约半分钟）
    python scripts/ratchet.py check coverage         测试覆盖率：先跑 scripts/test-all.sh --cov
    python scripts/ratchet.py write types routes     改好了一批，把新的数记下来（进 git）

记在 scripts/ratchet.json，一个包（服务）一个数：

    types      mypy 报的错误数
    routes     成功时返回什么没写明的接口数：前端的类型由接口说明生成，没写明就是 any。
               流式、文件接口写 response_class（StreamingResponse、FileResponse）就不算
    coverage   测试跑到的行占百分之几。上下浮动 1 个百分点以内不管
               以流水线的为准：本机有沙箱镜像，评测的用例多跑一些，atlas_bench 会高 3 个百分点左右

★ 变少了也不通过，要求跑一次 write：不记下来，下一个人又能加回去，等于没有变好。
★ 新的包、新的服务没有记录，按 0 个算：从第一天就不许有。
"""

from __future__ import annotations

import base64
import collections
import json
import os
import re
import subprocess
import sys
import tempfile
import tomllib
from collections.abc import Callable, Mapping
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
BASELINE = ROOT / "scripts/ratchet.json"
#: 覆盖率允许的浮动（百分点）：有的用例看环境跳过，本机和流水线会差一点
TOLERANCE = 1.0
_SHOWN = 20

Counts = dict[str, float]


def _package(path: str) -> str | None:
    """agent-platform/services/agent/src/atlas_agent/x.py → atlas_agent"""
    m = re.search(r"(?:^|/)src/([^/]+)/", path)
    return m[1] if m else None


# ───────────────────────────── 类型


def types() -> tuple[Counts, dict[str, list[str]]]:
    out = subprocess.run(
        [sys.executable, "-m", "mypy", "--no-error-summary", "--hide-error-context", "--no-pretty"],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    if out.returncode not in (0, 1):  # 1 = 有类型错误；2 = 没跑起来
        raise SystemExit(f"mypy 没跑起来：\n{out.stdout[-2000:]}{out.stderr[-2000:]}")
    found: dict[str, list[str]] = collections.defaultdict(list)
    for line in out.stdout.splitlines():
        if ": error: " in line and (package := _package(line.split(":", 1)[0])):
            found[package].append(line)
    return {k: len(v) for k, v in found.items()}, found


# ───────────────────────────── 接口返回什么


def routes() -> tuple[Counts, dict[str, list[str]]]:
    services = sorted(p.parent.name for p in ROOT.glob("**/services/*/src/atlas_*/__main__.py"))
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
        documents = dict(zip(services, pool.map(lambda s: _openapi(s, env), services), strict=True))
    found = {
        name.removeprefix("atlas_"): vague
        for name, document in documents.items()
        if document and (vague := _vague_routes(document))
    }
    return {k: len(v) for k, v in found.items()}, found


def _openapi(package: str, env: Mapping[str, str]) -> Any:
    out = subprocess.run(
        [sys.executable, "-m", package, "openapi"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        env=env,
    )
    if out.returncode:
        raise SystemExit(f"{package} 导不出接口说明：\n{out.stderr[-2000:]}")
    return json.loads(out.stdout)


def _vague_routes(document: Mapping[str, Any]) -> list[str]:
    out = []
    for path, methods in document["paths"].items():
        for method, operation in methods.items():
            for status, response in operation.get("responses", {}).items():
                content = response.get("content", {}).get("application/json")
                if status.startswith("2") and content is not None and _vague(content["schema"]):
                    out.append(f"{method.upper()} {path}")
    return out


def _vague(schema: Mapping[str, Any]) -> bool:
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
        return not isinstance(values, Mapping) or _vague(values)
    return kind is None


# ───────────────────────────── 覆盖率


def coverage() -> tuple[Counts, dict[str, list[str]]]:
    from coverage import Coverage

    data = Coverage(config_file=str(ROOT / "pyproject.toml"))
    data.load()
    config = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    lines: dict[str, list[int]] = collections.defaultdict(lambda: [0, 0])
    for source in config["tool"]["coverage"]["run"]["source"]:
        for path in sorted((ROOT / source).rglob("*.py")):
            relative = str(path.relative_to(ROOT))
            package = _package(relative)
            if package is None or "/migrations/" in relative:
                continue
            _, statements, _, missing, _ = data.analysis2(str(path))
            lines[package][0] += len(statements) - len(missing)
            lines[package][1] += len(statements)
    return {k: round(100 * hit / total, 1) for k, (hit, total) in lines.items() if total}, {}


# ───────────────────────────── 比

CHECKS: dict[str, Callable[[], tuple[Counts, dict[str, list[str]]]]] = {
    "types": types,
    "routes": routes,
    "coverage": coverage,
}
_WHAT = {"types": "类型错误", "routes": "没写明返回什么的接口"}


def _compare_counts(
    name: str, now: Counts, was: Counts, details: Mapping[str, list[str]]
) -> list[str]:
    problems = []
    for key in sorted({*now, *was}):
        have, limit = int(now.get(key, 0)), int(was.get(key, 0))
        if have > limit:
            problems.append(f"{key}：{_WHAT[name]}从 {limit} 个变成 {have} 个。现在的全部：")
            problems += [f"    {line}" for line in details.get(key, [])[:_SHOWN]]
            if have > _SHOWN:
                problems.append(f"    …… 还有 {have - _SHOWN} 个")
        elif have < limit:
            problems.append(
                f"{key}：{_WHAT[name]}从 {limit} 个减到 {have} 个，变好了。"
                f"跑 python scripts/ratchet.py write {name} 记下来，和代码一起提交"
            )
    return problems


def _compare_coverage(now: Counts, was: Counts) -> list[str]:
    return [
        f"{key}：覆盖率从 {was[key]}% 掉到 {now.get(key, 0)}%。给新加的代码补测试"
        for key in sorted(was)
        if now.get(key, 0) < was[key] - TOLERANCE
    ]


def main(argv: list[str]) -> int:
    if len(argv) < 2 or argv[0] not in ("check", "write") or not set(argv[1:]) <= CHECKS.keys():
        print(__doc__)
        return 2
    baseline = json.loads(BASELINE.read_text(encoding="utf-8")) if BASELINE.exists() else {}
    problems: list[str] = []
    for name in argv[1:]:
        now, details = CHECKS[name]()
        was = baseline.get(name, {})
        if argv[0] == "write":
            baseline[name] = dict(sorted(now.items()))
        elif name == "coverage":
            problems += _compare_coverage(now, was)
            print("覆盖率：" + "，".join(f"{k} {v}%" for k, v in sorted(now.items())))
        else:
            problems += _compare_counts(name, now, was, details)
            print(f"{_WHAT[name]}：共 {int(sum(now.values()))} 个")
    if argv[0] == "write":
        text = json.dumps(baseline, ensure_ascii=False, indent=2)
        BASELINE.write_text(text + "\n", encoding="utf-8")
    print("\n".join(problems) or ("记下了" if argv[0] == "write" else "没有变差"))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
