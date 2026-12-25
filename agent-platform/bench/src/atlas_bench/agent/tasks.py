from __future__ import annotations

from pathlib import Path

import yaml

from ..settings import BENCH_DIR, REPO_ROOT
from .schema import AgentExperimentConfig, Expectation, Task

__all__ = ["TASK_DIRS", "list_suites", "load_suite", "select_tasks"]

TASK_DIRS = [BENCH_DIR / "agent-tasks", REPO_ROOT / "var" / "bench" / "agent-tasks"]
_FILE_MAX = 2 * 1024 * 1024


def _suite_dir(name: str) -> Path:
    for base in TASK_DIRS:
        if (base / name).is_dir():
            return base / name
    raise FileNotFoundError(f"找不到任务套件 {name}（在 {', '.join(map(str, TASK_DIRS))} 下）")


def _read_files(fdir: Path) -> dict[str, str | bytes]:
    files: dict[str, str | bytes] = {}
    if not fdir.is_dir():
        return files
    for f in sorted(p for p in fdir.rglob("*") if p.is_file()):
        if f.stat().st_size > _FILE_MAX:
            raise ValueError(f"{f} 超过 {_FILE_MAX} 字节")
        data = f.read_bytes()
        try:
            files[f.relative_to(fdir).as_posix()] = data.decode("utf-8")
        except UnicodeDecodeError:
            files[f.relative_to(fdir).as_posix()] = data
    return files


def _shared_expect(sdir: Path) -> list[Expectation]:
    path = sdir / "_shared" / "expect.yaml"
    if not path.is_file():
        return []
    return [Expectation.model_validate(x) for x in yaml.safe_load(path.read_text("utf-8")) or []]


def load_suite(name: str) -> list[Task]:
    tasks: list[Task] = []
    sdir = _suite_dir(name)
    shared = _read_files(sdir / "_shared" / "files")
    common = _shared_expect(sdir)
    for spec in sorted(sdir.glob("*/task.yaml")):
        tdir = spec.parent
        raw = yaml.safe_load(spec.read_text(encoding="utf-8")) or {}
        files = {**shared, **_read_files(tdir / "files")}
        task = Task(id=f"{name}/{tdir.name}", suite=name, files=files, dir=str(tdir), **raw)
        if common:
            own = {x.key() for x in task.expect}
            task.expect = [*(x for x in common if x.key() not in own), *task.expect]
        tasks.append(task)
    return tasks


def list_suites() -> list[tuple[str, int, Path]]:
    out = []
    for base in TASK_DIRS:
        if base.exists():
            for d in sorted(p for p in base.iterdir() if p.is_dir()):
                out.append((d.name, len(list(d.glob("*/task.yaml"))), d))
    return out


def select_tasks(cfg: AgentExperimentConfig, limit: int | None = None) -> list[Task]:
    tasks = [t for s in cfg.suites for t in load_suite(s)]
    if cfg.tags_any:
        tasks = [t for t in tasks if set(t.tags) & set(cfg.tags_any)]
    if cfg.tags_none:
        tasks = [t for t in tasks if not set(t.tags) & set(cfg.tags_none)]
    n = limit if limit is not None else cfg.limit
    return tasks[:n] if n else tasks
