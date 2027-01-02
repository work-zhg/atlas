from __future__ import annotations

from types import SimpleNamespace
from typing import Any
from uuid import UUID, uuid4

from atlas_agent.executor.collaboration import _judge_instructions
from atlas_engine.contracts.ledger import Entry
from atlas_engine.contracts.model import user_says
from atlas_engine.runtime import Instruction


class FakeLedger:
    def __init__(self, by_thread: dict[UUID, list[str]]) -> None:
        self._by_thread = by_thread

    async def user_inputs(self, thread_id: UUID) -> list[Entry]:
        return [user_says(text) for text in self._by_thread.get(thread_id, [])]


async def _told(ledger: FakeLedger, thread: Any) -> list[Instruction]:
    return await _judge_instructions(ledger, thread)  # type: ignore[arg-type]


async def test_a_root_thread_is_judged_by_its_own_user_messages() -> None:
    thread = SimpleNamespace(thread_uuid=uuid4(), root_thread_uuid=None, parent_thread_uuid=None)
    told = await _told(FakeLedger({thread.thread_uuid: ["统计行数", "再画个图"]}), thread)
    assert told == [Instruction("user", "统计行数"), Instruction("user", "再画个图")]


async def test_a_subagent_is_judged_by_the_root_users_words_plus_its_brief() -> None:
    root = uuid4()
    thread = SimpleNamespace(thread_uuid=uuid4(), root_thread_uuid=root, parent_thread_uuid=root)
    ledger = FakeLedger({root: ["整理周报"], thread.thread_uuid: ["汇总本周提交"]})
    told = await _told(ledger, thread)
    assert told == [Instruction("user", "整理周报"), Instruction("delegator", "汇总本周提交")]
