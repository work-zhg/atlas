from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from atlas_base import localize

from ..bots import Button
from ..db.models import Notification
from ..i18n import t

__all__ = ["Letter"]

_TITLE_MAX = 100
_TEXT_MAX = 18_000
_LINES_MAX = 20


def _cut(text: str, most: int) -> str:
    return text if len(text) <= most else f"{text[: most - 1]}…"


@dataclass(frozen=True)
class Letter:
    title: str
    text: str
    button: Button | None

    @classmethod
    def of(cls, notifications: Sequence[Notification], web_base_url: str) -> Letter:
        base = web_base_url.rstrip("/")
        if len(notifications) == 1:
            return cls._single(notifications[0], base)
        return cls._digest(notifications, base)

    @classmethod
    def _single(cls, n: Notification, base: str) -> Letter:
        title: str
        match n.kind:
            case "waiting":
                title, go = t("notification.waitingTitle", title=n.title), t("notification.handle")
            case "failed":
                title, go = t("notification.failedTitle", title=n.title), t("notification.open")
            case "paused":
                title, go = t("notification.pausedTitle", title=n.title), t("notification.open")
            case _:
                title, go = n.title, t("notification.open")
        parts = [
            "\n\n".join(s for s in (f"**{localize(i['title'])}**", localize(i["body"])) if s)
            for i in n.items
        ]
        path = n.link or f"/chat/{n.thread_uuid}"
        return cls(
            _cut(localize(title), _TITLE_MAX),
            _cut("\n\n".join(parts), _TEXT_MAX),
            Button(go, f"{base}{path}") if base else None,
        )

    @classmethod
    def _digest(cls, notifications: Sequence[Notification], base: str) -> Letter:
        lines = [f"- **{n.title}** {localize(i['title'])}" for n in notifications for i in n.items]
        more = len(lines) - _LINES_MAX
        if more > 0:
            lines = [*lines[:_LINES_MAX], localize(t("notification.more", count=more))]
        return cls(
            localize(t("notification.digestTitle", count=len(notifications))),
            _cut("\n".join(lines), _TEXT_MAX),
            Button(t("notification.open"), f"{base}/notifications") if base else None,
        )
