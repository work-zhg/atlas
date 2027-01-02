from __future__ import annotations

import hashlib
import json
import time
from collections.abc import Callable, Sequence
from typing import Any

from atlas_engine.contracts.calls import CallRecord
from atlas_engine.contracts.errors import RunStuck
from atlas_engine.contracts.ledger import Entry
from atlas_engine.i18n import t
from atlas_engine.kernel.context.blocks import note
from atlas_engine.kernel.turn import Turn, notice

__all__ = ["REPEAT_STATE", "RepeatWatch"]

REPEAT_STATE = "repeat"
REPEATED = (
    "已经连着 {n} 步开了一样的单子，结果也一样。再做一遍不会有新的结果：换个办法，"
    "或者告诉用户卡在哪。"
)


class RepeatWatch:
    def __init__(
        self,
        *,
        warn_at: int = 3,
        stop_at: int = 6,
        gap_s: float = 60.0,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self._warn_at = warn_at
        self._stop_at = stop_at
        self._gap_s = gap_s
        self._clock = clock

    def seen(self, turn: Turn, batch: Sequence[CallRecord]) -> tuple[dict[str, Any], Entry | None]:
        now = self._clock()
        digest = _digest(batch)
        last = turn.state.get(REPEAT_STATE) or {}
        again = last.get("digest") == digest and now - float(last.get("at") or 0) <= self._gap_s
        count = int(last.get("count") or 0) + 1 if again else 1
        state = {REPEAT_STATE: {"digest": digest, "count": count, "at": now}}
        if count != self._warn_at:
            return state, None
        return state, notice(note("repeated", REPEATED.format(n=count)), run_id=turn.run_id)

    def check(self, turn: Turn) -> None:
        last = turn.state.get(REPEAT_STATE) or {}
        if int(last.get("count") or 0) >= self._stop_at:
            raise RunStuck(t("limit.stuck", steps=self._stop_at))


def _digest(batch: Sequence[CallRecord]) -> str:
    shape = [
        (record.call.name, record.call.args, record.result.text if record.result else "")
        for record in batch
    ]
    said = json.dumps(shape, ensure_ascii=False, sort_keys=True, default=str)
    return hashlib.sha256(said.encode()).hexdigest()[:32]
