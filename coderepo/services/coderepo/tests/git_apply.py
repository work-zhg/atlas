from __future__ import annotations

import os
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

OWN_SETTINGS = {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull}
FLAGS = ["--index", "--recount", "--ignore-whitespace", "--whitespace=fix", "--binary", "-3"]


def git_apply(files: dict[str, bytes], patch: str) -> dict[str, bytes] | str:
    with TemporaryDirectory() as home:
        root = Path(home)

        def git(*args: str, given: bytes = b"") -> subprocess.CompletedProcess[bytes]:
            return subprocess.run(
                ["git", *args],
                cwd=root,
                input=given,
                capture_output=True,
                env=os.environ | OWN_SETTINGS,
            )

        git("init", "-q")
        for name, raw in files.items():
            (root / name).parent.mkdir(parents=True, exist_ok=True)
            (root / name).write_bytes(raw)
        git("-c", "core.autocrlf=false", "add", "-A")
        done = git("apply", *FLAGS, given=patch.encode())
        if done.returncode:
            return done.stderr.decode()
        return {
            str(f.relative_to(root)): f.read_bytes()
            for f in root.rglob("*")
            if f.is_file() and ".git" not in f.relative_to(root).parts
        }
