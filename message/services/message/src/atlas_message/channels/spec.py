from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal

__all__ = ["ChannelKind", "ChannelSpec", "CredentialField", "OptionField"]

type ChannelKind = Literal["app", "group"]


@dataclass(frozen=True)
class CredentialField:
    code: str
    label: str
    secret: bool = False
    required: bool = True


@dataclass(frozen=True)
class OptionField:
    code: str
    label: str
    hint: str


@dataclass(frozen=True)
class ChannelSpec:
    code: str
    name: str
    fields: tuple[CredentialField, ...]
    steps: tuple[str, ...]
    text_limit: Callable[[], int]
    notify_batch: int
    options: tuple[OptionField, ...] = ()
    kind: ChannelKind = "app"
