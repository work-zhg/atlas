from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime

from ..db.models import Entry
from .supersession import Forgotten
from .values import EntryConflict

__all__ = ["LatestWins", "Verdict"]


@dataclass
class Verdict:
    heads: dict[int, Entry] = field(default_factory=dict)
    skipped: list[int] = field(default_factory=list)
    conflicts: list[EntryConflict] = field(default_factory=list)


class LatestWins:
    @staticmethod
    def judge(occurred_at: datetime, currents: Mapping[int, Entry | Forgotten]) -> Verdict:
        verdict = Verdict()
        for number, now in currents.items():
            if isinstance(now, Forgotten):
                if now.at is not None and now.at > occurred_at:
                    verdict.conflicts.append(_conflict(number, None, now.at))
                else:
                    verdict.skipped.append(number)
            elif now.occurred_at > occurred_at:
                verdict.conflicts.append(_conflict(number, now.number, now.occurred_at))
            else:
                verdict.heads[now.number] = now
        return verdict


def _conflict(number: int, current: int | None, at: datetime) -> EntryConflict:
    return {"number": number, "current": current, "current_at": at.isoformat()}
