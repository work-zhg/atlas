from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol

__all__ = ["SystemOrder"]


class _Entry(Protocol):
    @property
    def code(self) -> str: ...

    @property
    def after(self) -> tuple[str, ...]: ...


class SystemOrder:
    def __init__(self, entries: Sequence[_Entry]) -> None:
        self._codes = [e.code for e in entries]
        self._after = {e.code: tuple(e.after) for e in entries}
        for code, deps in self._after.items():
            missing = [d for d in deps if d not in self._after]
            if missing:
                raise ValueError(f"系统登记里 {code} 依赖了没登记的系统：{', '.join(missing)}")
        self._before = {
            c: tuple(o for o in self._codes if c in self._after[o]) for c in self._codes
        }
        self._create = {c: i for i, c in enumerate(self._sorted(self._after))}
        self._delete = {c: i for i, c in enumerate(self._sorted(self._before))}

    def _sorted(self, waits: dict[str, tuple[str, ...]]) -> list[str]:
        left = list(self._codes)
        out: list[str] = []
        while left:
            ready = next((c for c in left if all(d in out for d in waits[c])), None)
            if ready is None:
                raise ValueError(f"系统登记里的依赖有环：{', '.join(left)}")
            out.append(ready)
            left.remove(ready)
        return out

    def for_create(self, codes: Sequence[str]) -> list[str]:
        return sorted(codes, key=lambda c: self._create[c])

    def for_delete(self, codes: Sequence[str]) -> list[str]:
        return sorted(codes, key=lambda c: self._delete[c])
