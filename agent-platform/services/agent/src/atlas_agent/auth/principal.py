from __future__ import annotations

from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, field
from uuid import UUID

from atlas_base import DEFAULT_TIMEZONE, SOURCE_LOCALE

__all__ = ["HUMAN_CALLERS", "LEVEL_RANK", "Principal"]

LEVEL_RANK = {"NONE": 0, "READ": 1, "WRITE": 2, "OWNER": 3}

HUMAN_CALLERS = frozenset({"gateway", "unknown"})


@dataclass(frozen=True)
class Principal:
    uid: UUID
    auth_uid: UUID = None  # type: ignore[assignment]
    caller_app: str = "unknown"
    tenant_id: str | None = None
    name: str = ""
    locale: str = SOURCE_LOCALE
    timezone: str = DEFAULT_TIMEZONE
    operations: frozenset[str] = field(default_factory=frozenset)
    data_levels: Mapping[str, str] = field(default_factory=dict)
    data_check: Callable[[str, str], Awaitable[str]] | None = field(
        default=None, compare=False, repr=False
    )

    def __post_init__(self) -> None:
        if self.auth_uid is None:
            object.__setattr__(self, "auth_uid", self.uid)

    def has(self, op: str) -> bool:
        return op in self.operations

    def has_all_data(self, data_code: str, level: str = "READ") -> bool:
        return LEVEL_RANK[self.data_levels.get(data_code, "NONE")] >= LEVEL_RANK[level]

    @property
    def app(self) -> str | None:
        return None if self.caller_app in HUMAN_CALLERS else self.caller_app
