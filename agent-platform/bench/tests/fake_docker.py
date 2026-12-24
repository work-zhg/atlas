"""假的 docker：评测代码拼好的 docker 命令，落到一个临时目录里执行。

容器里的 /workspace、/verifier、/tmp 换成临时目录下的同名目录（命令和拷进来的文本文件里的都换）。
没有隔离：只用来跑仓库里自带的题目、参考答案和校验脚本，不跑模型写的代码。
"""

from __future__ import annotations

import asyncio
import re
import shutil
import sys
from pathlib import Path
from typing import Any

import pytest

_PATHS = re.compile(r"(?<![\w./-])/(workspace|verifier|tmp)(?![\w-])")


class FakeDocker:
    def __init__(self, root: Path) -> None:
        self._root = root
        self.running: set[str] = set()
        self.commands: list[tuple[str, ...]] = []

    def install(self, monkeypatch: pytest.MonkeyPatch) -> None:
        real = asyncio.create_subprocess_exec

        async def spawn(program: str, *args: str, **kw: Any) -> asyncio.subprocess.Process:
            if program != "docker":
                return await real(program, *args, **kw)
            self.commands.append(args)
            argv, cwd = getattr(self, f"_{args[0]}")(list(args[1:]))
            return await real(*argv, cwd=cwd, **kw)

        monkeypatch.setattr(asyncio, "create_subprocess_exec", spawn)

    # ── 子命令：返回 (真正执行的命令, 工作目录)

    def _run(self, args: list[str]) -> tuple[list[str], Path]:
        opts, rest = self._options(args, flags={"-d", "--rm"})
        name = opts["--name"][0]
        for d in ("workspace", "verifier", "tmp"):
            (self._root / name / d).mkdir(parents=True)
        for volume in opts.get("-v", []):
            source, target = volume.removesuffix(":ro").rsplit(":", 1)
            self._copy(Path(source), name, target)
        if "-d" in opts:
            self.running.add(name)
            return ["true"], self._root
        return self._in(name, rest[1:])

    def _cp(self, args: list[str]) -> tuple[list[str], Path]:
        name, _, target = args[1].partition(":")
        self._copy(Path(args[0]), self._up(name), target)
        return ["true"], self._root

    def _exec(self, args: list[str]) -> tuple[list[str], Path]:
        opts, rest = self._options(args, flags={"-d", "-i"})
        argv, cwd = self._in(self._up(rest[0]), rest[1:])
        if rest[1] == "chown":
            return ["true"], cwd
        if "-d" in opts:
            argv = ["sh", "-c", '"$@" >/dev/null 2>&1 &', "sh", *argv]
        return argv, cwd

    def _rm(self, args: list[str]) -> tuple[list[str], Path]:
        self.running.discard(args[-1])
        return ["true"], self._root

    # ──

    def _up(self, name: str) -> str:
        assert name in self.running, f"容器没在运行：{name}"
        return name

    @staticmethod
    def _options(args: list[str], *, flags: set[str]) -> tuple[dict[str, list[str]], list[str]]:
        opts: dict[str, list[str]] = {}
        while args and args[0].startswith("-"):
            key = args.pop(0)
            opts.setdefault(key, []).append("" if key in flags else args.pop(0))
        return opts, args

    def _local(self, name: str, text: str) -> str:
        return _PATHS.sub(lambda m: f"{self._root / name}/{m.group(1)}", text)

    def _in(self, name: str, argv: list[str]) -> tuple[list[str], Path]:
        """在容器里执行：python3 用跑测试的这个解释器。"""
        python = f'python3() {{ "{sys.executable}" "$@"; }}; python() {{ python3 "$@"; }}; '
        script = [self._local(name, a) for a in argv]
        if script[:2] == ["sh", "-c"]:
            script[2] = python + script[2]
        return script, self._root / name / "workspace"

    def _copy(self, source: Path, name: str, target: str) -> None:
        to = Path(self._local(name, target))
        for p in sorted(source.rglob("*")):
            if not p.is_file() or "__pycache__" in p.parts:
                continue
            dest = to / p.relative_to(source)
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(p, dest)
            try:
                text = p.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                continue
            dest.write_text(self._local(name, text), encoding="utf-8")
