"""发布前在本机检查，都过了才让 GitHub 构建镜像。

    uv run python scripts/release_images.py            检查 main 上最新的提交，过了就开始构建
    uv run python scripts/release_images.py --check    只检查，不构建

★ 查的是远程 main 上的提交，放在单独的 worktree 里，和你工作区里没提交的改动无关。
★ 单元测试只跑受影响的：和这台机器上一次通过的提交比；第一次、或者加 --all-tests，就全部跑。
要开着 Docker 和本机的数据库（make up），装好 node 和 pnpm。
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import time
from collections.abc import Mapping
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CACHE = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / "atlas"
PLACE = CACHE / "release"
LOGS = CACHE / "release-logs"
PASSED = "refs/atlas/passed"
START = "refs/tags/build-images"
AT_ONCE = 5

PREPARE = {
    "Python 依赖": "uv sync --all-packages --locked",
    "前端依赖": "pnpm install --frozen-lockfile --prefer-offline",
    "手机 App 依赖": "cd agent-platform/mobile && pnpm install --frozen-lockfile --prefer-offline",
}
CHECKS = {
    "密钥": '"$(scripts/tool.sh gitleaks)" git --redact --no-banner --verbose .',
    "格式": "make lint",
    "依赖方向": "make arch",
    "项目约定": "make conventions",
    "错误码": "make errors",
    "界面文字": "make i18n",
    "集成测试用例": "make itest-check",
    "C4 图": "make c4",
    "配置文件": "make config-check",
    "Python 类型": "make types",
    "接口类型": "make api-types-check",
    "数据库迁移": "make migrations-check",
    "告警和看板": "make alerts-check",
    "前端类型": "pnpm -r typecheck && pnpm --filter atlas-web check:browser-apis",
    "前端测试": "pnpm -r --if-present test",
    "手机 App": (
        "cd agent-platform/mobile && pnpm typecheck"
        ' && pnpm exec expo export --platform android --output-dir "$(mktemp -d)"'
    ),
}


@dataclass(frozen=True)
class Outcome:
    name: str
    passed: bool
    seconds: int
    log: Path


def _git(*args: str, cwd: Path = ROOT) -> str:
    done = subprocess.run(["git", *args], cwd=cwd, stdout=subprocess.PIPE, text=True, check=True)
    return done.stdout.strip()


def passed_before() -> str:
    return _git("for-each-ref", "--format=%(objectname)", PASSED)


def check_out(commit: str) -> None:
    if (PLACE / ".git").exists():
        _git("checkout", "--quiet", "--detach", commit, cwd=PLACE)
        return
    PLACE.parent.mkdir(parents=True, exist_ok=True)
    _git("worktree", "prune")
    _git("worktree", "add", "--quiet", "--detach", str(PLACE), commit)


def run(name: str, command: str) -> Outcome:
    log = LOGS / f"{name}.log"
    env = {k: v for k, v in os.environ.items() if k != "VIRTUAL_ENV"}
    env["EXPO_PUBLIC_DEFAULT_SERVER"] = "https://atlas.example.com"
    started = time.monotonic()
    with log.open("w", encoding="utf-8") as out:
        done = subprocess.run(
            ["bash", "-c", command], cwd=PLACE, env=env, stdout=out, stderr=subprocess.STDOUT
        )
    return Outcome(name, done.returncode == 0, round(time.monotonic() - started), log)


def run_all(commands: Mapping[str, str]) -> list[Outcome]:
    failed = []
    with ThreadPoolExecutor(AT_ONCE) as pool:
        for done in as_completed([pool.submit(run, *item) for item in commands.items()]):
            outcome = done.result()
            print(
                f"{'✓' if outcome.passed else '✗'} {outcome.name}  {outcome.seconds} 秒", flush=True
            )
            if not outcome.passed:
                failed.append(outcome)
    for outcome in failed:
        lines = outcome.log.read_text(encoding="utf-8", errors="replace").splitlines()
        print(f"\n—— {outcome.name}，全文在 {outcome.log}", *lines[-30:], sep="\n")
    return failed


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--all-tests", action="store_true")
    args = parser.parse_args(argv)
    if missing := [name for name in ("docker", "node", "pnpm", "uv") if not shutil.which(name)]:
        print("本机没有：" + "、".join(missing) + "。node 和 pnpm 用 22 版的：nvm use 22")
        return 1

    _git("fetch", "--quiet", "origin", "main")
    commit = _git("rev-parse", "FETCH_HEAD")
    print(_git("show", "-s", "--format=检查 %h %s", commit), flush=True)
    check_out(commit)
    LOGS.mkdir(parents=True, exist_ok=True)

    since = "" if args.all_tests else passed_before()
    tests = f"uv run python scripts/run_tests.py --cov --jobs {max(2, (os.cpu_count() or 2) // 2)}"
    if since:
        tests += f" --since {since}"
    if run_all(PREPARE) or run_all({"单元测试": tests, **CHECKS}):
        return 1
    _git("update-ref", PASSED, commit)
    print("全部通过")
    if args.check:
        return 0
    if _git("ls-remote", "origin", START):
        _git("push", "--quiet", "origin", "--delete", START)
    _git("push", "--quiet", "origin", f"{commit}:{START}")
    print("GitHub 开始构建镜像：https://github.com/work-zhg/atlas/actions/workflows/images.yml")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
