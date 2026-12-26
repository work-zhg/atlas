from __future__ import annotations

from collections.abc import Sequence

from ..bots import Button
from ..db.models import Agent, Approval, Run, Thread

__all__ = ["Wording"]

_TITLE_MAX = 100
_WHAT_MAX = 200


def _cut(text: str, most: int) -> str:
    text = " ".join(text.split())
    return text if len(text) <= most else f"{text[: most - 1]}…"


def _lasted(run: Run) -> str:
    if run.started_at is None or run.finished_at is None:
        return ""
    minutes = int((run.finished_at - run.started_at).total_seconds()) // 60
    hours, rest = divmod(minutes, 60)
    if not hours:
        return f"，用时 {max(minutes, 1)} 分钟"
    return f"，用时 {hours} 小时 {rest} 分钟" if rest else f"，用时 {hours} 小时"


class Wording:
    def __init__(self, web_base_url: str, thread: Thread, agent: Agent) -> None:
        self._base = web_base_url.rstrip("/")
        self._thread = thread
        self._agent = agent

    def waiting(self, pending: Sequence[Approval]) -> tuple[str, str, Button | None]:
        first = pending[0]
        match first.kind:
            case "question":
                state, go = "待回答", "去回答"
                what = str(first.args["questions"][0]["question"])
            case "takeover":
                state, go, what = "待接管", "去接管", first.reason or "需要接管浏览器"
            case "plan":
                state, go, what = "待批准", "去批准", "提交了一份计划"
            case _:
                state, go = "待批准", "去批准"
                what = first.reason or f"申请使用 {first.tool_name}"
        lines = [f"智能体「{self._agent.name}」：{_cut(what, _WHAT_MAX)}"]
        if len(pending) > 1:
            lines.append(f"共 {len(pending)} 项待处理")
        return self._title(state), "\n\n".join(lines), self._button(go)

    def ended(self, run: Run) -> tuple[str, str, Button | None]:
        done = run.status == "succeeded"
        text = f"智能体「{self._agent.name}」{_lasted(run)}"
        button = self._button("查看" if done else "查看原因")
        return self._title("已完成" if done else "未完成"), text, button

    def _title(self, state: str) -> str:
        return _cut(f"{state}：{self._thread.title or self._agent.name}", _TITLE_MAX)

    def _button(self, words: str) -> Button | None:
        url = f"{self._base}/chat/{self._thread.thread_uuid}"
        return Button(words, url) if self._base else None
