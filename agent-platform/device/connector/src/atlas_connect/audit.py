from __future__ import annotations

import time
from collections import deque
from pathlib import Path

from atlas_base.texts import localize

__all__ = ["AuditLog"]


class AuditLog:
    def __init__(self, path: Path) -> None:
        self._path = path

    def record(self, kind: str, detail: str) -> None:
        line = f"{time.strftime('%m-%d %H:%M:%S')}  {localize(kind):<10}  {localize(detail)}\n"
        self._path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with self._path.open("a", encoding="utf-8") as f:
            f.write(line)

    def tail(self, n: int = 50) -> list[str]:
        if not self._path.exists():
            return []
        with self._path.open(encoding="utf-8") as f:
            return [line.rstrip("\n") for line in deque(f, maxlen=n)]
