from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

__all__ = ["ChannelSpec", "CredentialField"]


@dataclass(frozen=True)
class CredentialField:
    code: str
    label: str
    secret: bool = False


@dataclass(frozen=True)
class ChannelSpec:
    code: str
    name: str
    fields: tuple[CredentialField, ...]
    steps: tuple[str, ...]
    text_limit: Callable[[], int]
    notify_batch: int
