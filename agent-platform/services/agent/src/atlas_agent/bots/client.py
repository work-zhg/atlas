from __future__ import annotations

import logging
from collections.abc import Collection, Mapping
from dataclasses import asdict, dataclass
from typing import Any
from uuid import UUID

import httpx
from atlas_servicekit import ErrorBody, internal_client

from ..errors import AppError, Conflict, DependencyUnavailable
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
            raise MessageUnavailable("消息服务暂时连不上，请稍后再试") from exc
        if r.status_code >= 500:
            raise MessageUnavailable(ErrorBody.read(r).message or "消息服务暂时不可用，请稍后再试")
        if r.status_code >= 400:
            said = ErrorBody.read(r)
            raise MessageRejected(r.status_code, said.code, said.message)
        return r.json() if r.content else None

    async def channels(self) -> list[dict[str, Any]]:
        return await self._call("GET", "/channels")

    async def create_bot(
        self,
        bot: UUID,
        *,
        channel: str,
        name: str,
        credential: Mapping[str, str],
        options: Mapping[str, str],
    ) -> dict[str, Any]:
        return await self._call(
            "POST",
            "/bots",
            {
                "id": str(bot),
                "channel": channel,
                "name": name,
                "credential": dict(credential),
                "options": dict(options),
            },
        )

    async def bots(self, ids: Collection[UUID]) -> dict[str, dict[str, Any]]:
        if not ids:
            return {}
        found = await self._call("POST", "/bots/batch", {"ids": [str(i) for i in ids]})
        return {b["id"]: b for b in found}

    async def replace_credential(self, bot: UUID, credential: Mapping[str, str]) -> dict[str, Any]:
        return await self._call("PUT", f"/bots/{bot}/credential", {"credential": dict(credential)})

    async def set_options(self, bot: UUID, options: Mapping[str, str]) -> dict[str, Any]:
        return await self._call("PUT", f"/bots/{bot}/options", {"options": dict(options)})

    async def delete_bot(self, bot: UUID) -> None:
        try:
            await self._call("DELETE", f"/bots/{bot}")
        except MessageRejected as exc:
            if exc.status_code != 404:
                raise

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
        if len(text) > _TEXT_MAX:
            text = f"{text[:_TEXT_MAX]}\n\n（太长了，后面的请到网页上看）"
        message = {
            "id": message_id,
            "chat_id": str(chat),
            "title": title,
            "text": text,
            "button": asdict(button) if button else None,
            "live": live,
        }
        await self._call("POST", "/messages", {"messages": [message]})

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
            "title": title,
            "text": text,
            "button": asdict(button) if button else None,
        }
        await self._call("POST", "/notices", {"notices": [body]})


def message_client(settings: Settings) -> MessageClient:
    if not settings.message_url:
        raise MessageNotConnected("没有接入消息服务")
    return MessageClient(settings.message_url, timeout_s=settings.message_timeout_s)
