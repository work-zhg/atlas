from __future__ import annotations

import logging
from collections.abc import Collection
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlencode
from uuid import UUID

import httpx
from atlas_base import localize
from atlas_servicekit import ErrorBody, internal_client

from ..errors import AppError, Conflict, DependencyUnavailable
from ..i18n import t
from ..outbound import outbound_headers
from ..settings import Settings

__all__ = [
    "Button",
    "MessageClient",
    "MessageNotConnected",
    "MessageRejected",
    "MessageUnavailable",
    "message_client",
]

logger = logging.getLogger(__name__)

_TEXT_MAX = 95_000


@dataclass(frozen=True)
class Button:
    text: str
    url: str

    def shown(self) -> dict[str, str]:
        return {"text": localize(self.text), "url": self.url}


class MessageUnavailable(DependencyUnavailable):
    code = "MESSAGE_UNAVAILABLE"


class MessageNotConnected(Conflict):
    code = "MESSAGE_NOT_CONNECTED"


class MessageRejected(AppError):
    code = "MESSAGE_REJECTED"

    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(message, code=code)
        self.status_code = 400 if status == 422 else status


class MessageClient:
    default_transport: httpx.AsyncBaseTransport | None = None

    def __init__(self, base_url: str, *, timeout_s: float) -> None:
        self._base_url = base_url.rstrip("/")
        self._timeout = timeout_s

    async def _call(self, method: str, path: str, body: Any = None) -> Any:
        try:
            async with internal_client(
                "message", timeout=self._timeout, transport=MessageClient.default_transport
            ) as client:
                r = await client.request(
                    method, f"{self._base_url}/v1{path}", json=body, headers=outbound_headers()
                )
        except httpx.HTTPError as exc:
            logger.warning("消息服务不可达：%s %s：%s", method, path, type(exc).__name__)
            raise MessageUnavailable(t("bot.unreachable")) from exc
        if r.status_code >= 500:
            raise MessageUnavailable(ErrorBody.read(r).message or t("bot.unavailable"))
        if r.status_code >= 400:
            said = ErrorBody.read(r)
            raise MessageRejected(r.status_code, said.code, said.message)
        return r.json() if r.content else None

    async def channels(self) -> list[dict[str, Any]]:
        return await self._call("GET", "/channels")

    async def selectable(self, *, channel: str, q: str) -> dict[str, Any]:
        query = {"kind": "app", "channel": channel, "q": q}
        return await self._call("GET", f"/bots/selectable?{urlencode(query)}")

    async def bots(self, ids: Collection[UUID]) -> dict[str, dict[str, Any]]:
        if not ids:
            return {}
        found = await self._call("POST", "/bots/batch", {"ids": [str(i) for i in ids]})
        return {b["id"]: b for b in found}

    async def write_live(self, chat: UUID, key: str, text: str) -> float | None:
        body = {"id": key, "chat_id": str(chat), "text": text[:_TEXT_MAX]}
        try:
            state = await self._call("PUT", "/messages/live", body)
        except MessageRejected as exc:
            if exc.code == "CHAT_NOT_FOUND":
                raise
            logger.warning("消息服务不接流式输出：%s", exc.code)
            return None
        return float(state["wait_s"]) if state["live"] else None

    async def send(
        self,
        chat: UUID,
        message_id: str,
        *,
        title: str,
        text: str,
        button: Button | None = None,
        live: str | None = None,
    ) -> None:
        text = localize(text)
        if len(text) > _TEXT_MAX:
            text = t("bot.tooLong", text=text[:_TEXT_MAX])
        message = {
            "id": message_id,
            "chat_id": str(chat),
            "title": localize(title),
            "text": localize(text),
            "button": button.shown() if button else None,
            "live": live,
        }
        await self._call("POST", "/messages", {"messages": [message]})

    async def delivered(self, notices: Collection[UUID]) -> dict[str, dict[str, Any]]:
        if not notices:
            return {}
        found = await self._call("POST", "/notices/batch", {"ids": [str(n) for n in notices]})
        return {n["id"]: n for n in found}

    async def notify(
        self,
        notice: UUID,
        bot: UUID,
        uid: UUID,
        *,
        title: str,
        text: str,
        button: Button | None = None,
    ) -> None:
        body = {
            "id": str(notice),
            "bot_id": str(bot),
            "to": [str(uid)],
            "title": localize(title),
            "text": localize(text),
            "button": button.shown() if button else None,
        }
        await self._call("POST", "/notices", {"notices": [body]})


def message_client(settings: Settings) -> MessageClient:
    if not settings.message_url:
        raise MessageNotConnected(t("bot.notConnected"))
    return MessageClient(settings.message_url, timeout_s=settings.message_timeout_s)
