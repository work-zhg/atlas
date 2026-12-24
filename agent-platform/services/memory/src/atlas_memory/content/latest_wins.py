"""写入判先后：时间晚的为准（§3.5）。

    现在的有效条目时间晚于本次写入   → 本次写入作废（已有更新的信息）
    遗忘的时间晚于本次写入           → 本次写入作废
    否则                              → 删除那条有效条目（遗忘的就只做新增）

时间相同按「后到的为准」继续。两次写入如果互相没看到对方、又都只做新增，两条会同时存在 ——
服务端不判断语义，留给下一次写入这个主题的客户端清理（§6.2）。
"""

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
    #: 要删的有效条目（编号 → 条目；几个编号可能指向同一条）
    heads: dict[int, Entry] = field(default_factory=dict)
    #: 已被更早地遗忘、因而只做新增的编号
    skipped: list[int] = field(default_factory=list)
    #: 已有更新的信息的编号；不为空 = 本次作废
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
