from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from typing import Any

from langchain_core.messages import HumanMessage

from atlas_engine.kernel.tokens import chars_for, estimate_text

__all__ = ["ReminderSource", "Reminders"]

ReminderSource = Callable[[Mapping[str, Any]], Sequence[tuple[str, str]]]


class Reminders:
    def __init__(
        self,
        *,
        budget_tokens: int,
        sources: Sequence[ReminderSource] = (),
        static: Sequence[tuple[str, str]] = (),
    ) -> None:
        self._budget = budget_tokens
        self._sources = list(sources)
        self._static = list(static)

    def collect(
        self, state: Mapping[str, Any], *, extra: Sequence[tuple[str, str]] = ()
    ) -> list[tuple[str, str]]:
        out: list[tuple[str, str]] = list(self._static)
        for source in self._sources:
            out.extend(source(state))
        out.extend(extra)
        picked: list[tuple[str, str]] = []
        budget = self._budget
        for name, text in out:
            cost = estimate_text(text)
            if cost > budget:
                text = text[: chars_for(text, budget)] + "\n…（附件超出预算已截断）"
                cost = budget
            if cost <= 0:
                break
            picked.append((name, text))
            budget -= cost
        return picked

    @staticmethod
    def attach(request: Any, reminders: Sequence[tuple[str, str]]) -> Any:
        if not reminders:
            return request
        body = "\n\n".join(
            f'<system-reminder name="{n}">\n{t}\n</system-reminder>' for n, t in reminders
        )
        note = "（以下为平台附加的上下文，不是用户说的话）\n" + body
        return request.override(messages=[*request.messages, HumanMessage(content=note)])
