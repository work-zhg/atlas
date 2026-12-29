from __future__ import annotations

import json
import os
import re
import shutil
import tempfile
from collections.abc import Iterable, Sequence
from dataclasses import asdict, dataclass, replace
from enum import Enum
from pathlib import Path

from .git import Git, refusal
from .stop import Stop
from .tree import EMPTY, Entry, Trees

__all__ = ["Pending", "Pushed", "State", "WorkCopy", "conversation", "locale"]

_STATE = "atlas-wiki.json"
_ROOT = "/repos/wiki"
_AUTHOR = re.compile(r"^\s*(?P<name>[^<>]+?)\s*<(?P<email>[^<>\s]+)>\s*$")
_RACED = re.compile(
    r"\[rejected\]|cannot lock ref|failed to update ref|incorrect old value|reference already",
    re.I,
)
_REMOTE = re.compile(r"^remote:\s*(error:)?")
_REFUSED = re.compile(r"^!\t.*\[remote rejected\]\s*(\((?P<why>.*)\))?$", re.M)


def conversation() -> str | None:
    return os.environ.get("ATLAS_THREAD_ID") or None


def locale() -> str:
    return os.environ.get("ATLAS_LOCALE") or "zh-CN"


class Pushed(Enum):
    DONE = "done"
    RACED = "raced"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class Pending:
    commit: str
    snapshot: str
    work: str


@dataclass(frozen=True)
class State:
    url: str
    branch: str
    project: str
    author: str
    agent: str = ""
    attempts: int = 0
    pending: Pending | None = None

    @property
    def person(self) -> tuple[str, str]:
        found = _AUTHOR.match(self.author)
        if found is None:
            raise Stop("--author 要写成「名称 <邮箱>」，两样都在「准备修改」的结果里")
        return found["name"], found["email"]


class WorkCopy:
    def __init__(self, at: Path, state: State) -> None:
        self.at = at
        self.state = state
        self.git = Git(at)
        self.trees = Trees(self.git)

    @staticmethod
    def place(project: str) -> Path:
        root = Path(os.environ.get("ATLAS_WIKI_DIR") or _ROOT)
        return root / (conversation() or "shared") / project

    @classmethod
    def open(cls, state: State) -> WorkCopy:
        at = cls.place(state.project)
        if (at / ".git" / _STATE).is_file():
            old = cls.load(at)
            work = cls(at, replace(state, pending=old.state.pending))
            work.git.run("remote", "set-url", "origin", state.url)
        else:
            at.mkdir(parents=True, exist_ok=True)
            work = cls(at, state)
            work.git.run("init", "-q", "-b", state.branch)
            work.git.call("remote", "remove", "origin")
            work.git.run("remote", "add", "origin", state.url)
        if work.has_lfs:
            work.git.run("lfs", "install", "--local", "--skip-smudge")
        work.save_state()
        return work

    @classmethod
    def load(cls, at: Path) -> WorkCopy:
        raw = json.loads((at / ".git" / _STATE).read_text())
        pending = raw.pop("pending")
        return cls(at, State(**raw, pending=Pending(**pending) if pending else None))

    @classmethod
    def here(cls, given: str | None) -> WorkCopy:
        start = Path(given or ".").resolve()
        for at in (start, *start.parents):
            if (at / ".git" / _STATE).is_file():
                return cls.load(at)
        raise Stop("这里不是用 open.py 打开的项目：先 cd 到 open.py 打印的目录，再运行")

    def save_state(self, **changes: object) -> None:
        self.state = replace(self.state, **changes)  # type: ignore[arg-type]
        text = json.dumps(asdict(self.state), ensure_ascii=False)
        (self.at / ".git" / _STATE).write_text(text)

    @property
    def has_lfs(self) -> bool:
        return shutil.which("git-lfs") is not None

    @property
    def tip_ref(self) -> str:
        return f"refs/remotes/origin/{self.state.branch}"

    @property
    def head(self) -> str:
        done = self.git.call("rev-parse", "-q", "--verify", "HEAD^{commit}")
        return done.stdout.decode().strip() or EMPTY

    def fetch(self, *, depth: int | None = 1) -> str:
        how = [f"--depth={depth}"] if depth else (["--unshallow"] if self.shallow else [])
        self.git.run(
            "fetch",
            "-q",
            "--no-tags",
            *how,
            "origin",
            f"+refs/heads/{self.state.branch}:{self.tip_ref}",
        )
        return self.git.text("rev-parse", self.tip_ref)

    @property
    def shallow(self) -> bool:
        return self.git.text("rev-parse", "--is-shallow-repository") == "true"

    def published(self, commit: str, tip: str) -> bool:
        self.fetch(depth=50)
        return commit == tip or self.git.ok("merge-base", "--is-ancestor", commit, tip)

    def snapshot(self) -> str:
        with tempfile.TemporaryDirectory(prefix="wiki-index-") as tmp:
            index = Path(tmp) / "index"
            now = self.at / ".git" / "index"
            if now.is_file():
                shutil.copy2(now, index)
            env = {"GIT_INDEX_FILE": str(index)}
            self.git.run("add", "-A", "--", ".", env=env)
            return self.git.text("write-tree", env=env)

    def move(self, commit: str, was: str, to: str) -> None:
        changes = self.trees.diff(was, to, renames=False)
        for change in changes:
            if change.new is None and change.old_path is not None:
                self._remove(self.at / change.old_path)
        written = [c.path for c in changes if c.path is not None]
        if written:
            with tempfile.TemporaryDirectory(prefix="wiki-index-") as tmp:
                env = {"GIT_INDEX_FILE": str(Path(tmp) / "index")}
                self.git.run("read-tree", to, env=env)
                names = "".join(f"{p}\0" for p in written).encode(errors="surrogateescape")
                self.git.run("checkout-index", "-f", "-z", "--stdin", data=names, env=env)
        self.git.run("reset", "-q", "--mixed", commit)

    def _remove(self, path: Path) -> None:
        path.unlink(missing_ok=True)
        for folder in path.parents:
            if folder == self.at or any(folder.iterdir()):
                return
            folder.rmdir()

    def commit(self, tree: str, parent: str, message: str) -> str:
        name, email = self.state.person
        env = {
            f"GIT_{who}_{what}": value
            for who in ("AUTHOR", "COMMITTER")
            for what, value in (("NAME", name), ("EMAIL", email))
        }
        made = self.git.run(
            "commit-tree", tree, "-p", parent, "-F", "-", data=message.encode(), env=env
        )
        return made.decode().strip()

    def push(self, commit: str) -> Pushed:
        done = self.git.call(
            "push", "--porcelain", "origin", f"{commit}:refs/heads/{self.state.branch}"
        )
        said = (done.stdout + done.stderr).decode(errors="replace")
        if done.returncode == 0:
            self.git.run("update-ref", self.tip_ref, commit)
            return Pushed.DONE
        if _RACED.search(said):
            return Pushed.RACED
        if (why := refusal(said)) is not None:
            raise Stop(f"没有保存：{why}。")
        refused = _REFUSED.search(said)
        if refused is not None:
            raise Stop(f"没有保存：仓库拒绝了这次推送（{_reasons(said) or refused['why']}）。")
        return Pushed.UNKNOWN

    def large(self, paths: Iterable[str]) -> set[str]:
        names = "".join(f"{p}\0" for p in paths).encode(errors="surrogateescape")
        if not names:
            return set()
        raw = self.git.run("check-attr", "-z", "--stdin", "filter", data=names)
        parts = raw.decode(errors="surrogateescape").split("\0")
        return {p for p, value in zip(parts[::3], parts[2::3], strict=False) if value == "lfs"}

    def content(self, entry: Entry, path: str) -> bytes:
        data = self.trees.blobs([entry.blob]).get(entry.blob, b"")
        if not self.trees.is_pointer(data):
            return data
        if not self.has_lfs:
            raise Stop(f"沙箱里没有安装 Git LFS，不能读取大文件「{path}」")
        env = {"GIT_LFS_SKIP_SMUDGE": "0"}
        return self.git.run("lfs", "smudge", "--", path, data=data, env=env)

    def download(self, paths: Sequence[str]) -> list[str]:
        files = self.trees.files(self.head)
        done = []
        for path in paths:
            at = self.at / path
            entry = files.get(path)
            if entry is None or not at.is_file():
                continue
            with at.open("rb") as opened:
                if not self.trees.is_pointer(opened.read(64)):
                    continue
            at.write_bytes(self.content(entry, path))
            done.append(path)
        return done


def _reasons(said: str) -> str:
    told = [_REMOTE.sub("", line).strip() for line in said.splitlines() if _REMOTE.match(line)]
    return "；".join(line for line in told if line)[:300]
