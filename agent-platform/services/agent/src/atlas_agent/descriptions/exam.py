from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Collection, Iterable, Sequence
from itertools import batched

from ..capability.candidates import Candidates
from ..capability.selector import Ask, CapabilitySelector, Choice, Pick, picks_of
from ..db.models import DescriptionQuestion
from .material import Answer
from .model import AGAIN_AFTER_S

__all__ = ["Exam", "ExamStopped", "Score", "is_right"]

AT_ONCE = 10
_TIMEOUT_S = 60.0


def is_right(question: DescriptionQuestion, answer: Answer) -> bool:
    if question.should_use:
        return answer.used
    return not answer.used or (answer.whole and question.origin == "sibling")


class Score:
    def __init__(
        self, questions: Iterable[DescriptionQuestion], answers: dict[str, Answer]
    ) -> None:
        self.asked = [q for q in questions if str(q.question_uuid) in answers]
        self._answers = answers
        self.wrong = [q for q in self.asked if not is_right(q, self.of(q))]

    def of(self, question: DescriptionQuestion) -> Answer:
        return self._answers[str(question.question_uuid)]

    @property
    def total(self) -> int:
        return len(self.asked)

    @property
    def good(self) -> bool:
        return len(self.wrong) * 10 <= self.total

    def better_than(self, other: Score) -> bool:
        return len(self.wrong) < len(other.wrong) or not (self.wrong or other.wrong)


class ExamStopped(RuntimeError):
    pass


class Exam:
    def __init__(self, ask: Ask, candidates: Candidates) -> None:
        self._selector = CapabilitySelector(ask, timeout_s=_TIMEOUT_S)
        self._candidates = candidates
        self.picks = tuple(picks_of(candidates).values())

    async def ask(self, texts: Collection[str]) -> AsyncIterator[dict[str, Sequence[Pick]]]:
        # 逐个：一批最多同时问十题，问完一批先存，再问下一批
        for some in batched(texts, AT_ONCE, strict=False):
            # 逐个：一题单独问一次大模型，和对话里的挑选一样
            said = await asyncio.gather(*(self._one(text) for text in some))
            yield {
                text: choice.picks
                for text, choice in zip(some, said, strict=True)
                if choice is not None
            }
            if None in said:
                raise ExamStopped("模型没有回答")

    async def _one(self, text: str) -> Choice | None:
        # 逐个：同一题没有答上来，隔一会儿再问
        for wait in (*AGAIN_AFTER_S, None):
            choice = await self._selector.choose(text, self._candidates)
            if choice.via == "model":
                return choice
            if wait is not None:
                await asyncio.sleep(wait)
        return None
