from __future__ import annotations

import re
import tomllib
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath
from typing import Any

import httpx
import yaml

__all__ = ["DEFAULT_REF", "FIRST_BATCH", "REPO", "convert_task", "import_tbench"]

REPO = "harbor-framework/terminal-bench-2"
DEFAULT_REF = "2fd12b88aafdd04a52c298e3940bcb189f9766d6"
SUITE = "tbench"
FIRST_BATCH = (
    "regex-log",
    "fix-git",
    "cobol-modernization",
    "overfull-hbox",
    "openssl-selfsigned-cert",
    "nginx-request-logging",
    "sqlite-with-gcov",
    "log-summary-date-ranges",
    "kv-store-grpc",
    "sqlite-db-truncate",
    "cancel-async-tasks",
    "constraints-scheduling",
    "git-leak-recovery",
    "vulnerable-secret",
    "configure-git-webserver",
)
_WANTED = re.compile(r"^(task\.toml|instruction\.md|environment/Dockerfile|tests/.+|solution/.+)$")
_WORKDIR = re.compile(r"(?im)^\s*WORKDIR\s+(\S+)")
_CATEGORY = {
    "security": "security",
    "data-processing": "data",
    "data-science": "data",
    "data-querying": "data",
    "software-engineering": "code",
    "debugging": "code",
}


def convert_task(src: Path, dst: Path) -> dict[str, Any]:
    meta = tomllib.loads((src / "task.toml").read_text(encoding="utf-8"))
    env, info = meta["environment"], meta.get("metadata") or {}
    dockerfile = src / "environment" / "Dockerfile"
    found = _WORKDIR.findall(dockerfile.read_text(encoding="utf-8")) if dockerfile.exists() else []
    workdir = found[-1] if found else "/"
    instruction = (src / "instruction.md").read_text(encoding="utf-8").strip()
    category = str(info.get("category") or "")
    task = {
        "category": _CATEGORY.get(category, "cli"),
        "tags": ["tbench", category, str(info.get("difficulty") or "")],
        "instruction": f"Working directory: {workdir}\n\n{instruction}",
        "verifier": {
            "mode": "sandbox",
            "command": "bash /tests/test.sh",
            "timeout_s": float(meta["verifier"]["timeout_sec"]),
            "dest": "/tests",
            "cwd": workdir,
            "reward_file": "/logs/verifier/reward.txt",
        },
        "budget": {"wall_s": float(meta["agent"]["timeout_sec"])},
        "agent_patch": {"sandbox": {"image": env["docker_image"], "profile": "bench"}},
    }
    dst.mkdir(parents=True, exist_ok=True)
    for name, target in (("tests", "verifier"), ("solution", "solution")):
        for f in sorted((src / name).rglob("*")) if (src / name).is_dir() else []:
            if f.is_file():
                out = dst / target / f.relative_to(src / name)
                out.parent.mkdir(parents=True, exist_ok=True)
                out.write_bytes(f.read_bytes())
    (dst / "task.yaml").write_text(
        yaml.safe_dump(task, allow_unicode=True, sort_keys=False, width=100), encoding="utf-8"
    )
    return task


def _fetch(client: httpx.Client, ref: str, names: list[str], into: Path) -> None:
    tree = client.get(f"https://api.github.com/repos/{REPO}/git/trees/{ref}?recursive=1")
    tree.raise_for_status()
    by_task: dict[str, list[str]] = {}
    for e in tree.json()["tree"]:
        parts = PurePosixPath(e["path"]).parts
        if e["type"] == "blob" and len(parts) > 1:
            by_task.setdefault(parts[0], []).append("/".join(parts[1:]))
    for name in names:
        wanted = [rel for rel in by_task.get(name, []) if _WANTED.match(rel)]
        if "task.toml" not in wanted:
            raise SystemExit(f"{REPO}@{ref[:12]} 里没有任务 {name}")
        for rel in wanted:
            r = client.get(f"https://raw.githubusercontent.com/{REPO}/{ref}/{name}/{rel}")
            r.raise_for_status()
            out = into / name / rel
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(r.content)


def import_tbench(
    names: list[str], tasks_root: Path, *, ref: str = DEFAULT_REF, work: Path | None = None
) -> tuple[Path, list[str]]:
    names = names or list(FIRST_BATCH)
    work = work or tasks_root.parent / "cache" / "tbench" / ref
    with httpx.Client(timeout=120.0, follow_redirects=True) as client:
        missing = [n for n in names if not (work / n / "task.toml").exists()]
        if missing:
            _fetch(client, ref, missing, work)
    suite = tasks_root / SUITE
    for name in names:
        convert_task(work / name, suite / name)
    source = {
        "repo": f"https://github.com/{REPO}",
        "ref": ref,
        "imported_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "tasks": sorted({*_existing(suite), *names}),
    }
    (suite / "SOURCE.yaml").write_text(
        yaml.safe_dump(source, allow_unicode=True, sort_keys=False), encoding="utf-8"
    )
    images = sorted({f"docker.io/{_image(suite / name)}" for name in source["tasks"]})
    (suite / "images.txt").write_text("\n".join(images) + "\n", encoding="utf-8")
    return suite, names


def _image(task_dir: Path) -> str:
    raw = yaml.safe_load((task_dir / "task.yaml").read_text(encoding="utf-8"))
    return str(raw["agent_patch"]["sandbox"]["image"])


def _existing(suite: Path) -> list[str]:
    return [p.parent.name for p in suite.glob("*/task.yaml")]
