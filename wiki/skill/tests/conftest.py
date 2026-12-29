from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "package/scripts"))

from wikiskill.opening import Opening
from wikiskill.reverting import Reverting
from wikiskill.saving import Asked, Saving
from wikiskill.stop import Stop
from wikiskill.workcopy import State, WorkCopy

LIMITS = "# 订单导出\n\n范围：全部订单\n\n上限 5 万行\n\n格式：xlsx\n"


class World:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.remote = root / "remote.git"
        self.mate = root / "mate"
        self.git("init", "-q", "--bare", "-b", "main", str(self.remote), at=root)
        self.git("clone", "-q", str(self.remote), str(self.mate), at=root)
        self.push({"README.md": "# 订单后台\n", "产品/订单导出.md": LIMITS}, "新建项目")

    @staticmethod
    def git(*args: str, at: Path) -> str:
        who = ["-c", "user.name=同事", "-c", "user.email=mate@example.com"]
        done = subprocess.run(
            ["git", *who, "-c", "core.quotePath=false", *args], cwd=at, capture_output=True
        )
        assert done.returncode == 0, done.stderr.decode()
        return done.stdout.decode().strip()

    def push(self, files: dict[str, str | bytes | None], message: str) -> str:
        if self.git("ls-remote", "origin", at=self.mate):
            self.git("pull", "-q", "--rebase", "origin", "main", at=self.mate)
        for path, text in files.items():
            at = self.mate / path
            if text is None:
                at.unlink()
                continue
            at.parent.mkdir(parents=True, exist_ok=True)
            at.write_bytes(text.encode() if isinstance(text, str) else text)
        self.git("add", "-A", at=self.mate)
        self.git("commit", "-q", "-m", message, at=self.mate)
        self.git("push", "-q", "origin", "HEAD:main", at=self.mate)
        return self.tip

    @property
    def tip(self) -> str:
        return self.git("rev-parse", "main", at=self.remote)

    def read(self, path: str) -> str:
        return self.git("show", f"main:{path}", at=self.remote)

    def files(self) -> list[str]:
        return self.git("ls-tree", "-r", "--name-only", "main", at=self.remote).split("\n")

    def message(self) -> str:
        return self.git("log", "-1", "--format=%an <%ae>%n%B", "main", at=self.remote)

    def commits(self) -> int:
        return int(self.git("rev-list", "--count", "main", at=self.remote))

    @property
    def state(self) -> State:
        author = "林晓 <linxiao@example.com>"
        return State(f"file://{self.remote}", "main", "p1", author, "通用助手")

    def open(self, *files: str, discard: bool = False) -> WorkCopy:
        self.said = Opening(WorkCopy.open(self.state), files=files, discard=discard).run()
        return WorkCopy.load(WorkCopy.place("p1"))

    def save(self, *only: str, message: str = "修改上限", **asked: object) -> str:
        work = WorkCopy.load(WorkCopy.place("p1"))
        try:
            return Saving(work, Asked(message, only, **asked)).run()  # type: ignore[arg-type]
        except Stop as exc:
            return str(exc)

    def revert(self, commit: str) -> str:
        try:
            return Reverting(WorkCopy.load(WorkCopy.place("p1")), commit).run()
        except Stop as exc:
            return str(exc)


@pytest.fixture
def world(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> World:
    monkeypatch.setenv("ATLAS_WIKI_DIR", str(tmp_path / "repos"))
    monkeypatch.setenv("ATLAS_THREAD_ID", "talk-1")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", "/dev/null")
    monkeypatch.setenv("GIT_CONFIG_SYSTEM", "/dev/null")
    return World(tmp_path)
