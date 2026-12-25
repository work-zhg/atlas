from __future__ import annotations

import fcntl
import json
import os
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any

from .paths import VNC_PORT, Paths

__all__ = ["SLOTS", "SLOT_H", "SLOT_W", "ScreenTable", "Slot"]

SLOT_W, SLOT_H = 1920, 1080
SLOTS = int(os.environ.get("ATLAS_BROWSER_SLOTS", "6"))


@dataclass(frozen=True)
class Slot:
    index: int

    @property
    def left(self) -> int:
        return self.index * SLOT_W

    @property
    def bounds(self) -> dict[str, int]:
        return {"left": self.left, "top": 0, "width": SLOT_W, "height": SLOT_H}

    @property
    def clip(self) -> str:
        return f"{SLOT_W}x{SLOT_H}+{self.left}+0"

    @property
    def vnc_port(self) -> int:
        return VNC_PORT + self.index

    @property
    def token(self) -> str:
        return f"slot{self.index}"

    @classmethod
    def at(cls, left: int, slots: int = SLOTS) -> Slot:
        return cls(min(max(left // SLOT_W, 0), slots - 1))

    @classmethod
    def all(cls, slots: int = SLOTS) -> list[Slot]:
        return [cls(i) for i in range(slots)]


class ScreenTable:
    def __init__(self, paths: Paths, slots: int = SLOTS) -> None:
        self._paths = paths
        self._slots = slots

    def acquire(self, key: str) -> Slot:
        with self._locked() as table:
            now = time.time()
            if (row := table.get(key)) is None:
                taken = {r["slot"] for r in table.values()}
                free = [i for i in range(self._slots) if i not in taken]
                if free:
                    index = free[0]
                else:
                    oldest = min(table, key=lambda k: table[k]["used"])
                    index = table.pop(oldest)["slot"]
                row = table[key] = {"slot": index}
            row["used"] = now
            return Slot(row["slot"])

    def find(self, key: str) -> Slot | None:
        with self._locked() as table:
            row = table.get(key)
            return Slot(row["slot"]) if row is not None else None

    @contextmanager
    def _locked(self) -> Iterator[dict[str, Any]]:
        self._paths.ensure()
        with self._paths.screens_lock.open("w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            try:
                table: dict[str, Any] = json.loads(self._paths.screens.read_text())
            except (OSError, ValueError):
                table = {}
            table = {k: r for k, r in table.items() if r.get("slot", self._slots) < self._slots}
            yield table
            self._paths.screens.write_text(json.dumps(table))
