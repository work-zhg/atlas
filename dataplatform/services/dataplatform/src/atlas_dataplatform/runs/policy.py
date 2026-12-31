from __future__ import annotations

from datetime import timedelta

from .model import FailureKind

__all__ = ["RetryPolicy"]

_DELAYS = (timedelta(minutes=1), timedelta(minutes=5), timedelta(minutes=15))
_REPEATABLE = frozenset({FailureKind.TRANSIENT, FailureKind.STALLED})


class RetryPolicy:
    @staticmethod
    def next(kind: FailureKind, retries: int, *, copied: bool, live: bool) -> timedelta | None:
        if live:
            return None
        if kind not in _REPEATABLE and not (kind is FailureKind.CHECK and copied):
            return None
        return _DELAYS[retries] if retries < len(_DELAYS) else None
