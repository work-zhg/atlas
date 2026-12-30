"""单元测试：一个目录一个进程，几个同时跑；可以只跑受改动影响的。

    uv run python scripts/run_tests.py                       全部
    uv run python scripts/run_tests.py --since origin/main   只跑受影响的
    uv run python scripts/run_tests.py --since … --list      只看要跑哪些
    uv run python scripts/run_tests.py --cov                 再查覆盖率（scripts/ratchet.py）

--since 和那个提交比，没提交的改动也算。

改了一个包，用到它的包都要跑，依赖关系从 uv.lock 来；那里看不出来的，写在 USES、READS 里。
★ 测试读了没登记的文件就不过：不登记，以后改了那个文件，这里不知道要跑它。
"""

from __future__ import annotations

import argparse
import math
import os
import subprocess
import sys
import tempfile
import tomllib
from collections.abc import Collection, Iterable
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

import ratchet
from images import PythonLock

ROOT = Path(__file__).resolve().parents[1]
TESTING = "infra-platform/testing"
FILES_PER_RUN = 10

AFFECTS_ALL = (
    ".github/workflows/ci.yml",
    "pyproject.toml",
    "scripts/ratchet.py",
    "scripts/run_tests.py",
    TESTING,
    "uv.lock",
)
USED_BY_ALL = "atlas-servicekit"
READ_EVERYTHING = frozenset({"infra-platform/gateway/tests", "scripts/tests"})

USES: dict[str, tuple[str, ...]] = {
    "agent-platform/device/connector/tests": ("atlas-devicegw",),
    "agent-platform/services/agent/tests": (
        "atlas-connect",
        "atlas-devicegw",
        "atlas-knowledge",
        "atlas-mcpgateway",
        "atlas-memory",
    ),
    "kms/services/kms/tests": ("atlas-kmsclient",),
    "monitoring/services/monitoring/tests": ("atlas-mcpgateway", "atlas-skill"),
    "opscenter/services/opscenter/tests": ("atlas-usercenter",),
    "report/services/report/tests": ("atlas-mcpgateway", "atlas-skill"),
    "teamflow/services/teamflow/tests": ("atlas-mcpgateway", "atlas-skill"),
    "usercenter/services/usercenter/tests": ("atlas-knowledge",),
    "wiki/services/wiki/tests": ("atlas-mcpgateway",),
    "wiki/skill/tests": ("atlas-gitdoc", "atlas-skill"),
}
READS: dict[str, tuple[str, ...]] = {
    "agent-platform/bench/tests": (
        "agent-platform/libs/engine/src/atlas_engine/contracts",
        "agent-platform/services/agent/src/atlas_agent/sandbox/exec",
    ),
    "agent-platform/device/connector/tests": (
        "packages/chat-ui/src/lib/labels.ts",
        "packages/chat-ui/src/locales",
    ),
    "agent-platform/services/agent/tests": (
        "deploy/local/config/accounts.yaml",
        "deploy/local/otel",
    ),
    "monitoring/services/monitoring/tests": (
        "deploy/server/mcp-business-alerts.yaml",
        "monitoring/skill/package",
    ),
    "report/services/report/tests": (
        "deploy/local/observability/base-rules.yaml",
        "deploy/server/mcp-report-dashboards.yaml",
        "report/skill/package",
        "report/testdata",
    ),
    "teamflow/services/teamflow/tests": (
        "deploy/server/mcp-teamflow-flows.yaml",
        "deploy/server/mcp-teamflow.yaml",
        "teamflow/skill/package",
        "teamflow/testdata",
    ),
    "wiki/services/wiki/tests": ("deploy/server/mcp-wiki.yaml", "wiki/skill/package/SKILL.md"),
}


def _git(*args: str) -> list[str]:
    out = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, check=True)
    return [name for name in out.stdout.decode().split("\0") if name]


@dataclass(frozen=True)
class Run:
    directory: str
    paths: tuple[str, ...]
    title: str


@dataclass(frozen=True)
class Result:
    run: Run
    passed: bool
    output: str
    opened: frozenset[str]


class Suite:
    def __init__(self) -> None:
        config = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["tool"]
        self.directories: list[str] = config["pytest"]["ini_options"]["testpaths"]
        self.sources: list[str] = config["coverage"]["run"]["source"]
        self._lock = PythonLock((ROOT / "uv.lock").read_text(encoding="utf-8"))
        self._packages = {str(place): name for name, place in self._lock.ours.items()}
        self.inputs = {name: self._inputs(name) for name in self.directories}

    def _inputs(self, directory: str) -> frozenset[str]:
        home = str(PurePosixPath(directory).parent)
        packages = [USED_BY_ALL, *USES.get(directory, ())]
        if home in self._packages:
            packages.append(self._packages[home])
        found = {home, *AFFECTS_ALL, *READS.get(directory, ())}
        for package in packages:
            found |= {str(self._lock.directory(name)) for name in self._lock.closure(package)[1]}
        return frozenset(found)

    def depends_on(self, directory: str, path: str) -> bool:
        if directory in READ_EVERYTHING:
            return True
        file = PurePosixPath(path)
        return file.name != "README.md" and any(
            file.is_relative_to(place) for place in self.inputs[directory]
        )

    def affected(self, changed: Iterable[str]) -> list[str]:
        files = list(changed)
        return [
            name
            for name in self.directories
            if name in READ_EVERYTHING or any(self.depends_on(name, file) for file in files)
        ]

    def measurable(self, chosen: Collection[str]) -> list[str]:
        return [
            source
            for source in self.sources
            if all(
                name in chosen
                for name in self.directories
                if name not in READ_EVERYTHING and self.depends_on(name, source)
            )
        ]


def changed_since(commit: str) -> list[str] | None:
    known = subprocess.run(
        ["git", "cat-file", "-e", f"{commit}^{{commit}}"], cwd=ROOT, capture_output=True
    )
    if not commit or known.returncode:
        return None
    changed = _git("diff", "--name-only", "--no-renames", "-z", commit)
    return changed + _git("ls-files", "--others", "--exclude-standard", "-z")


def split(directory: str) -> list[Run]:
    files = sorted(str(p.relative_to(ROOT)) for p in (ROOT / directory).rglob("test_*.py"))
    parts = math.ceil(len(files) / FILES_PER_RUN)
    if parts <= 1:
        return [Run(directory, (directory,), directory)]
    return [
        Run(directory, tuple(files[i::parts]), f"{directory}（{i + 1}/{parts}）")
        for i in range(parts)
    ]


def execute(run: Run, number: int, work: Path, cov: bool) -> Result:
    opened = work / f"opened.{number}"
    path = os.pathsep.join(filter(None, [str(ROOT / TESTING), os.environ.get("PYTHONPATH")]))
    done = subprocess.run(
        [
            *(str(Path(sys.executable).with_name("pytest")), "-q"),
            *("-p", "opened_files", "-p", "no:cacheprovider"),
            *(("--cov", "--cov-report=") if cov else ()),
            *run.paths,
        ],
        cwd=ROOT,
        env=os.environ
        | {
            "COVERAGE_FILE": str(work / f"coverage.{number}"),
            "OPENED_FILES": str(opened),
            "PYTHONPATH": path,
        },
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    names = opened.read_text(encoding="utf-8").splitlines() if opened.is_file() else []
    prefix = f"{ROOT}{os.sep}"
    return Result(
        run,
        done.returncode == 0,
        done.stdout,
        frozenset(name.removeprefix(prefix) for name in names),
    )


def show(result: Result) -> None:
    on_github = "GITHUB_ACTIONS" in os.environ
    lines = result.output.strip().splitlines()
    print(f"{'✓' if result.passed else '✗'} {result.run.title}  {lines[-1] if lines else ''}")
    if result.passed:
        return
    print(
        f"::group::{result.run.title}\n{result.output}::endgroup::" if on_github else result.output
    )
    if on_github:
        failed = [line[:400] for line in lines if line.startswith(("FAILED ", "ERROR "))][:20]
        text = "\n".join(failed or lines[-5:]).replace("%", "%25").replace("\n", "%0A")
        print(f"::error title={result.run.title}::{text}")


def unregistered(suite: Suite, results: Iterable[Result]) -> list[str]:
    tracked = frozenset(_git("ls-files", "-z"))
    return sorted(
        {
            f"{result.run.directory} 读了 {name}"
            for result in results
            for name in result.opened & tracked
            if not suite.depends_on(result.run.directory, name)
        }
    )


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--since", metavar="提交")
    parser.add_argument("--list", action="store_true")
    parser.add_argument("--cov", action="store_true")
    parser.add_argument("--jobs", type=int, default=os.cpu_count() or 1)
    args = parser.parse_args(argv)

    suite = Suite()
    chosen = suite.directories
    if args.since is not None:
        changed = changed_since(args.since)
        if changed is None:
            print(f"找不到提交「{args.since}」，全部都跑")
        else:
            chosen = suite.affected(changed)
            print(f"和 {args.since[:12]} 比改了 {len(changed)} 个文件")
    print(f"要跑 {len(chosen)} / {len(suite.directories)} 个目录：", *chosen, sep="\n  ")
    if args.list:
        return 0

    runs = sorted((run for name in chosen for run in split(name)), key=lambda r: -len(r.paths))
    results = []
    with tempfile.TemporaryDirectory(prefix="atlas-tests-") as folder:
        work = Path(folder)
        with ThreadPoolExecutor(args.jobs) as pool:
            waiting = [pool.submit(execute, r, i, work, args.cov) for i, r in enumerate(runs)]
            for done in as_completed(waiting):
                results.append(done.result())
                show(results[-1])
        failed = [result.run.title for result in results if not result.passed]
        if failed:
            print(f"没通过（{len(failed)}/{len(runs)}）：", *failed, sep="\n  ")
            return 1
        if undeclared := unregistered(suite, results):
            print("测试读了没登记的文件，在 scripts/run_tests.py 的 USES 或 READS 里加上：")
            print("", *undeclared, sep="\n  ")
            return 1
        print(f"全部通过（{len(chosen)} 个目录）")
        if not args.cov:
            return 0
        everything = len(chosen) == len(suite.directories)
        data = ratchet.COLLECTED if everything else work / "coverage"
        combine = [sys.executable, "-m", "coverage", "combine", "-q"]
        subprocess.run(
            [*combine, *map(str, sorted(work.glob("coverage.*")))],
            cwd=ROOT,
            env=os.environ | {"COVERAGE_FILE": str(data)},
            check=True,
        )
        return ratchet.check(data, None if everything else suite.measurable(chosen))


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
