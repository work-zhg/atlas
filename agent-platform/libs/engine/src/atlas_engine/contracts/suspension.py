from __future__ import annotations

from typing import Literal, TypedDict

__all__ = [
    "SuspensionReason",
    "Wait",
    "WaitingOn",
    "merge_waits",
]

SuspensionReason = Literal["subagent", "approval", "replay"]


class Wait(TypedDict):
    reason: SuspensionReason
    token: str


WaitingOn = dict[str, Wait]


def merge_waits(old: WaitingOn | None, new: dict[str, Wait | None] | None) -> WaitingOn:
    merged = {**(old or {}), **(new or {})}
    return {k: v for k, v in merged.items() if v is not None}
