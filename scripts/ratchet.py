"""测试覆盖率只许变好：每个包记一个数（scripts/ratchet.json），合并时不许比记的低。

    python scripts/run_tests.py --cov        跑测试，和记的比，低了不过
    python scripts/ratchet.py check          用上一次全部跑完的结果再比一遍
    python scripts/ratchet.py write          把上一次全部跑完的数记下来（进 git）

只跑一部分测试时，只比用到它的测试都跑了的包，别的包收集不全，不比。

记的是测试跑到的行占百分之几，上下浮动 1 个百分点以内不管。以流水线打印的数为准：本机有沙箱镜像，
评测的用例多跑一些，atlas_bench 会高 3 个百分点左右。新的包没有记录，上线前补一行。

类型错误、没写明返回什么的接口不在这里：一个都不许有（uv run mypy、scripts/api_types.py check）。
"""

from __future__ import annotations

import collections
import json
import re
import sys
import tomllib
from collections.abc import Collection, Mapping
from pathlib import Path

from coverage import Coverage

ROOT = Path(__file__).resolve().parent.parent
BASELINE = ROOT / "scripts/ratchet.json"
COLLECTED = ROOT / ".coverage"
TOLERANCE = 1.0


def _package(path: str) -> str | None:
    m = re.search(r"(?:^|/)src/([^/]+)/", path)
    return m[1] if m else None


def measure(collected: Path, sources: Collection[str] | None = None) -> dict[str, float]:
    data = Coverage(data_file=str(collected), config_file=str(ROOT / "pyproject.toml"))
    data.load()
    config = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    lines: dict[str, list[int]] = collections.defaultdict(lambda: [0, 0])
    for source in config["tool"]["coverage"]["run"]["source"] if sources is None else sources:
        for path in sorted((ROOT / source).rglob("*.py")):
            relative = str(path.relative_to(ROOT))
            package = _package(relative)
            if package is None or "/migrations/" in relative:
                continue
            _, statements, _, missing, _ = data.analysis2(str(path))
            lines[package][0] += len(statements) - len(missing)
            lines[package][1] += len(statements)
    return {k: round(100 * hit / total, 1) for k, (hit, total) in sorted(lines.items()) if total}


def worse(now: Mapping[str, float], was: Mapping[str, float]) -> list[str]:
    return [
        f"{key}：覆盖率从 {was[key]}% 掉到 {now.get(key, 0)}%。给新加的代码补测试"
        for key in sorted(was)
        if now.get(key, 0) < was[key] - TOLERANCE
    ]


def check(collected: Path, sources: Collection[str] | None = None) -> int:
    now = measure(collected, sources)
    was = json.loads(BASELINE.read_text(encoding="utf-8"))
    if sources is not None:
        was = {package: value for package, value in was.items() if package in now}
    print("覆盖率：" + "，".join(f"{k} {v}%" for k, v in now.items()))
    problems = worse(now, was)
    print("\n".join(problems) or "没有变差")
    return 1 if problems else 0


def main(argv: list[str]) -> int:
    if argv not in (["check"], ["write"]):
        print(__doc__)
        return 2
    if argv == ["check"]:
        return check(COLLECTED)
    BASELINE.write_text(json.dumps(measure(COLLECTED), indent=2) + "\n", encoding="utf-8")
    print("记下了")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
