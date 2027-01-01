from __future__ import annotations

import time
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from atlas_engine.contracts.events import EventType
from atlas_engine.kernel.context._text import emit

__all__ = ["stage"]


@contextmanager
def stage(name: str, **about: Any) -> Iterator[dict[str, Any]]:
    began = time.monotonic()
    emit({"kind": EventType.STAGE_STARTED.value, "stage": name, **about})
    done: dict[str, Any] = {}
    try:
        yield done
    finally:
        spent = int((time.monotonic() - began) * 1000)
        emit(
            {
                "kind": EventType.STAGE_COMPLETED.value,
                "stage": name,
                "duration_ms": spent,
                **done,
            }
        )
