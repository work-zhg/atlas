from __future__ import annotations

from collections.abc import Sequence

from atlas_base import localize

from ..bots import Button
from ..db.models import Agent, Approval, Run, Thread
from ..i18n import t

__all__ = ["Wording"]

_TITLE_MAX = 100
_WHAT_MAX = 200


def _cut(text: str, most: int) -> str:
    text = " ".join(localize(text).split())
    return text if len(text) <= most else f"{text[: most - 1]}…"


def _lasted(name: str, run: Run) -> str:
    if run.started_at is None or run.finished_at is None:
        return t("model.agentNamed", name=name)
    minutes = int((run.finished_at - run.started_at).total_seconds()) // 60
    hours, rest = divmod(minutes, 60)
    if not hours:
        return t("reminder.tookMinutes", name=name, minutes=max(minutes, 1))
    if not rest:
        return t("reminder.tookHours", name=name, hours=hours)
    return t("reminder.tookHoursMinutes", name=name, hours=hours, rest=rest)


class Wording:
    def __init__(self, web_base_url: str, thread: Thread, agent: Agent) -> None:
        self._base = web_base_url.rstrip("/")
        self._thread = thread
        self._agent = agent

    def waiting(self, pending: Sequence[Approval]) -> tuple[str, str, Button | None]:
        first = pending[0]
        match first.kind:
            case "question":
                state, go = t("reminder.toAnswer"), t("reminder.answer")
                what = str(first.args["questions"][0]["question"])
            case "takeover":
                state, go, what = (
                    t("reminder.toTakeOver"),
                    t("reminder.takeOver"),
                    first.grounds or t("reminder.browserTakeover"),
                )
            case "plan":
                state, go, what = t("reminder.toApprove"), t("reminder.approve"), t("reminder.plan")
            case _:
                state, go = t("reminder.toApprove"), t("reminder.approve")
                what = first.grounds or t("reminder.wantsTool", tool_name=first.tool_name)
        lines = [t("reminder.waiting", agent_name=self._agent.name, what=_cut(what, _WHAT_MAX))]
        if len(pending) > 1:
            lines.append(t("reminder.pending", count=len(pending)))
        return self._title(state), "\n\n".join(map(localize, lines)), self._button(go)

    def ended(self, run: Run) -> tuple[str, str, Button | None]:
        done = run.status == "succeeded"
        text = _lasted(self._agent.name, run)
        button = self._button(t("bot.view") if done else t("bot.seeReason"))
        return self._title(t("reminder.done") if done else t("reminder.notDone")), text, button

    def _title(self, state: str) -> str:
        title = self._thread.title or self._agent.name
        return _cut(t("reminder.title", state=state, title=title), _TITLE_MAX)

    def _button(self, words: str) -> Button | None:
        url = f"{self._base}/chat/{self._thread.thread_uuid}"
        return Button(words, url) if self._base else None
