from __future__ import annotations

from .backfill import Backfiller
from .client import (
    MemoryClient,
    MemoryEntry,
    MemoryRejected,
    MemoryTopic,
    MemoryUnavailable,
    ScopeRef,
    make_memory_client,
)
from .runtime import (
    FORGET_MEMORY_TOOL,
    LOAD_MEMORY_TOOL,
    SAVE_MEMORY_TOOL,
    SOURCE_AGENT,
    SOURCE_BACKFILL,
    SOURCE_USER,
    MemoryRuntime,
    MemoryTurn,
)

__all__ = [
    "FORGET_MEMORY_TOOL",
    "LOAD_MEMORY_TOOL",
    "SAVE_MEMORY_TOOL",
    "SOURCE_AGENT",
    "SOURCE_BACKFILL",
    "SOURCE_USER",
    "Backfiller",
    "MemoryClient",
    "MemoryEntry",
    "MemoryRejected",
    "MemoryRuntime",
    "MemoryTopic",
    "MemoryTurn",
    "MemoryUnavailable",
    "ScopeRef",
    "make_memory_client",
    "make_memory_runtime",
]


def make_memory_runtime(settings: object, sessionmaker: object) -> MemoryRuntime | None:
    client = make_memory_client(settings)
    if client is None:
        return None
    return MemoryRuntime(settings, sessionmaker, client)  # type: ignore[arg-type]
