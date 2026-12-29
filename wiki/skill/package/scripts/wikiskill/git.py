from __future__ import annotations

import os
import re
import subprocess
from collections.abc import Mapping
from pathlib import Path

from .stop import Stop

__all__ = ["Git", "refusal"]

_CONFIG = (
    "core.autocrlf=false",
    "core.safecrlf=false",
    "core.quotePath=false",
    "commit.gpgSign=false",
    "gc.auto=0",
    "maintenance.auto=false",
    "http.lowSpeedLimit=1",
    "http.lowSpeedTime=120",
)
_ENV = {"GIT_TERMINAL_PROMPT": "0", "GIT_LFS_SKIP_SMUDGE": "1", "LC_ALL": "C.UTF-8"}
_DENIED = re.compile(
    r"\b40[13]\b|authentication failed|could not read username|permission denied"
    r"|access denied|not permitted|unauthorized",
    re.I,
)
_MISSING = re.compile(r"\b404\b|repository .*not found|couldn't find remote ref", re.I)


def refusal(said: str) -> str | None:
    if _DENIED.search(said):
        return "Git 服务没有接受这次请求：当前身份没有这个项目的权限，或者访问令牌已经失效"
    if _MISSING.search(said):
        return "找不到这个项目的仓库或分支：可能已删除，或者当前身份看不到它"
    return None


class Git:
    def __init__(self, at: Path) -> None:
        self.at = at

    def call(
        self, *args: str, data: bytes | None = None, env: Mapping[str, str] | None = None
    ) -> subprocess.CompletedProcess[bytes]:
        settings = [part for item in _CONFIG for part in ("-c", item)]
        return subprocess.run(
            ["git", *settings, *args],
            cwd=self.at,
            input=data if data is not None else b"",
            capture_output=True,
            env={**os.environ, **_ENV, **(env or {})},
            check=False,
        )

    def run(
        self, *args: str, data: bytes | None = None, env: Mapping[str, str] | None = None
    ) -> bytes:
        done = self.call(*args, data=data, env=env)
        if done.returncode != 0:
            said = done.stderr.decode(errors="replace").strip()
            raise Stop(refusal(said) or f"git {args[0]} 失败：{said[-600:]}")
        return done.stdout

    def text(self, *args: str, env: Mapping[str, str] | None = None) -> str:
        return self.run(*args, env=env).decode(errors="replace").strip()

    def ok(self, *args: str) -> bool:
        return self.call(*args).returncode == 0
