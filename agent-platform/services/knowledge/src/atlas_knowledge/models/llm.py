from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from collections.abc import Callable
from typing import Any, Protocol

import httpx

__all__ = ["AnthropicMessagesChat", "Breaker", "ChatModel", "OpenAICompatibleChat", "parse_json"]

logger = logging.getLogger(__name__)

_RETRY_STATUS = {408, 409, 425, 429, 500, 502, 503, 504}


class Breaker:
    def __init__(
        self,
        threshold: int = 3,
        cooldown_s: float = 60.0,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._threshold = threshold
        self._cooldown = cooldown_s
        self._clock = clock
        self._failures = 0
        self._until = 0.0

    @property
    def is_open(self) -> bool:
        return self._clock() < self._until

    def succeeded(self) -> None:
        self._failures = 0

    def failed(self) -> None:
        self._failures += 1
        if self._failures >= self._threshold:
            self._until = self._clock() + self._cooldown
            self._failures = 0


class ChatModel(Protocol):
    model: str

    async def complete(
        self,
        messages: list[dict[str, str]],
        *,
        max_tokens: int = 512,
        temperature: float = 0.0,
        json_mode: bool = False,
    ) -> str: ...


async def _post_json(
    client: httpx.AsyncClient, path: str, body: dict[str, Any], retries: int
) -> Any:
    delay = 1.0
    for attempt in range(retries + 1):
        try:
            r = await client.post(path, json=body)
        except httpx.TransportError:
            if attempt == retries:
                raise
        else:
            if r.status_code < 400:
                return r.json()
            if r.status_code not in _RETRY_STATUS or attempt == retries:
                r.raise_for_status()
        await asyncio.sleep(delay)
        delay *= 2
    raise RuntimeError("unreachable")


class OpenAICompatibleChat:
    def __init__(
        self,
        base_url: str,
        api_key: str,
        model: str,
        *,
        timeout_s: float = 60.0,
        max_retries: int = 3,
        transport: httpx.AsyncBaseTransport | None = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        self.model = model
        self._retries = max_retries
        self._client = httpx.AsyncClient(
            base_url=base_url.rstrip("/"),
            headers={
                **({"Authorization": f"Bearer {api_key}"} if api_key else {}),
                **(headers or {}),
            },
            timeout=timeout_s,
            transport=transport,
        )

    async def aclose(self) -> None:
        await self._client.aclose()

    def set_api_key(self, api_key: str) -> None:
        if api_key:
            self._client.headers["Authorization"] = f"Bearer {api_key}"
        else:
            self._client.headers.pop("Authorization", None)

    async def complete(
        self,
        messages: list[dict[str, str]],
        *,
        max_tokens: int = 512,
        temperature: float = 0.0,
        json_mode: bool = False,
    ) -> str:
        body: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "max_tokens": max_tokens,
            "temperature": temperature,
        }
        if json_mode:
            body["response_format"] = {"type": "json_object"}
        data = await _post_json(self._client, "/chat/completions", body, self._retries)
        return str(data["choices"][0]["message"].get("content") or "")


class AnthropicMessagesChat:
    def __init__(
        self,
        base_url: str,
        api_key: str,
        model: str,
        *,
        timeout_s: float = 60.0,
        max_retries: int = 3,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.model = model
        self._retries = max_retries
        self._client = httpx.AsyncClient(
            base_url=base_url.rstrip("/"),
            headers={
                "anthropic-version": "2023-06-01",
                **({"Authorization": f"Bearer {api_key}"} if api_key else {}),
            },
            timeout=timeout_s,
            transport=transport,
        )

    async def aclose(self) -> None:
        await self._client.aclose()

    def set_api_key(self, api_key: str) -> None:
        if api_key:
            self._client.headers["Authorization"] = f"Bearer {api_key}"
        else:
            self._client.headers.pop("Authorization", None)

    async def complete(
        self,
        messages: list[dict[str, str]],
        *,
        max_tokens: int = 512,
        temperature: float = 0.0,
        json_mode: bool = False,
        thinking: str = "none",
        thinking_tokens: int = 0,
    ) -> str:
        system = "\n\n".join(m["content"] for m in messages if m["role"] == "system")
        body: dict[str, Any] = {
            "model": self.model,
            "messages": [
                {"role": m["role"], "content": m["content"]}
                for m in messages
                if m["role"] != "system"
            ],
            "max_tokens": max_tokens + (thinking_tokens if thinking == "always_on" else 0),
            "temperature": temperature,
        }
        if system:
            body["system"] = system
        if thinking == "optional":
            body["thinking"] = {"type": "disabled"}
        data = await _post_json(self._client, "/messages", body, self._retries)
        return "".join(
            str(b.get("text") or "") for b in data.get("content") or () if b.get("type") == "text"
        )


def parse_json(text: str) -> Any:
    text = text.strip()
    if m := re.search(r"```(?:json)?\s*(.*?)```", text, re.S):
        text = m.group(1).strip()
    try:
        return json.loads(text)
    except ValueError:
        start = min((i for i in (text.find("{"), text.find("[")) if i >= 0), default=-1)
        if start < 0:
            raise
        return json.loads(text[start : max(text.rfind("}"), text.rfind("]")) + 1])
