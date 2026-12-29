from __future__ import annotations

import asyncio
import logging
import threading
import time
from collections.abc import Generator
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any
from urllib.parse import quote

import httpx
from atlas_tenancy import TenantScope, tenant_headers

from ..i18n import t
from .llm import AnthropicMessagesChat

if TYPE_CHECKING:
    from ..settings import KnowledgeSettings

__all__ = [
    "PlatformChat",
    "PlatformChats",
    "PlatformKeyAuth",
    "PlatformUnavailable",
    "ServiceKey",
    "ServiceKeys",
    "parse_client",
]

logger = logging.getLogger(__name__)


class PlatformUnavailable(RuntimeError):
    pass


def parse_client(spec: str | None) -> tuple[str, str] | None:
    if not spec:
        return None
    client_type, sep, code = spec.partition(":")
    if not sep or not client_type or not code:
        raise ValueError(f"客户端 Key 要写成「类型:编码」：{spec!r}")
    return client_type, code


@dataclass(frozen=True)
class ServiceKey:
    status: str
    key: str | None = None
    models: tuple[str, ...] = field(default_factory=tuple)
    thinking: dict[str, str] = field(default_factory=dict)

    @property
    def usable(self) -> bool:
        return self.status == "active" and bool(self.key)


class ServiceKeys:
    def __init__(
        self,
        platform_url: str,
        *,
        app_code: str,
        ttl_s: float = 60.0,
        timeout_s: float = 10.0,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self._http = httpx.Client(
            base_url=platform_url.rstrip("/"),
            timeout=timeout_s,
            trust_env=False,
            transport=transport,
            headers={"X-Caller-App": app_code},
        )
        self._ttl = ttl_s
        self._rows: dict[tuple[str, tuple[str, str]], tuple[float, ServiceKey]] = {}
        self._lock = threading.Lock()

    def close(self) -> None:
        self._http.close()

    def get(self, client: tuple[str, str], *, fresh: bool = False) -> ServiceKey:
        headers = tenant_headers()
        slot = (str(TenantScope.current()), client)
        with self._lock:
            row = self._rows.get(slot)
        if not fresh and row is not None and time.monotonic() - row[0] < self._ttl:
            return row[1]
        try:
            found = self._fetch(client, headers)
        except PlatformUnavailable:
            if row is None:
                raise
            logger.warning("模型管理平台不可用，沿用上次取到的客户端 Key（%s:%s）", *client)
            return row[1]
        with self._lock:
            self._rows[slot] = (time.monotonic(), found)
        return found

    def _fetch(self, client: tuple[str, str], headers: dict[str, str]) -> ServiceKey:
        try:
            r = self._http.get(
                f"/api/v1/keys/clients/{quote(client[0], safe='')}/{quote(client[1], safe='')}"
                "/credential",
                headers=headers,
            )
        except httpx.HTTPError as exc:
            raise PlatformUnavailable(t("model.platformDown", reason=type(exc).__name__)) from exc
        if r.status_code == 404:
            return ServiceKey(status="missing")
        if r.status_code >= 400:
            raise PlatformUnavailable(t("model.platformStatus", status=r.status_code))
        body = r.json()
        models = body.get("models") or ()
        return ServiceKey(
            status=str(body.get("status") or ""),
            key=body.get("key"),
            models=tuple(str(m["name"]) for m in models),
            thinking={
                str(m["name"]): str((m.get("capabilities") or {}).get("thinking") or "none")
                for m in models
            },
        )


def _require(found: ServiceKey, client: tuple[str, str]) -> str:
    if not found.usable or found.key is None:
        raise PlatformUnavailable(
            t("model.keyUnusable", client=":".join(client), status=found.status)
        )
    return found.key


class PlatformKeyAuth(httpx.Auth):
    def __init__(self, keys: ServiceKeys, client: tuple[str, str]) -> None:
        self._keys = keys
        self._client = client

    def auth_flow(self, request: httpx.Request) -> Generator[httpx.Request, httpx.Response]:
        key = _require(self._keys.get(self._client), self._client)
        request.headers["Authorization"] = f"Bearer {key}"
        response = yield request
        if response.status_code == 401:
            fresh = self._keys.get(self._client, fresh=True)
            if fresh.usable and fresh.key != key:
                request.headers["Authorization"] = f"Bearer {fresh.key}"
                yield request


class PlatformChat:
    def __init__(
        self,
        gateway_url: str,
        keys: ServiceKeys,
        client: tuple[str, str],
        model: str,
        *,
        timeout_s: float = 60.0,
        max_retries: int = 3,
        thinking_tokens: int = 4096,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.model = model
        self._keys = keys
        self._client = client
        self._thinking_tokens = thinking_tokens
        self._chat = AnthropicMessagesChat(
            f"{gateway_url.rstrip('/')}/universal/v1",
            "",
            model,
            timeout_s=timeout_s,
            max_retries=max_retries,
            transport=transport,
        )

    async def aclose(self) -> None:
        await self._chat.aclose()

    async def _key(self, *, fresh: bool = False) -> ServiceKey:
        found = await asyncio.to_thread(self._keys.get, self._client, fresh=fresh)
        _require(found, self._client)
        if self.model not in found.models:
            raise PlatformUnavailable(
                t("model.notAssigned", client=":".join(self._client), model=self.model)
            )
        return found

    async def complete(
        self,
        messages: list[dict[str, str]],
        *,
        max_tokens: int = 512,
        temperature: float = 0.0,
        json_mode: bool = False,
    ) -> str:
        found = await self._key()
        kwargs: dict[str, Any] = {
            "max_tokens": max_tokens,
            "temperature": temperature,
            "json_mode": json_mode,
            "thinking": found.thinking.get(self.model, "none"),
            "thinking_tokens": self._thinking_tokens,
        }
        self._chat.set_api_key(found.key or "")
        try:
            return await self._chat.complete(messages, **kwargs)
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code != 401:
                raise
        found = await self._key(fresh=True)
        self._chat.set_api_key(found.key or "")
        return await self._chat.complete(messages, **kwargs)


class PlatformChats:
    def __init__(self, gateway_url: str, keys: ServiceKeys, settings: KnowledgeSettings) -> None:
        self._gateway = gateway_url
        self._keys = keys
        self._settings = settings
        self._chats: dict[tuple[Any, ...], PlatformChat] = {}

    def enrich(self) -> PlatformChat | None:
        s = self._settings
        return self._get(s.enrich_model, timeout_s=s.llm_timeout_s, retries=3)

    def query(self) -> PlatformChat | None:
        s = self._settings
        return self._get(s.query_model or s.enrich_model, timeout_s=s.query_timeout_s, retries=0)

    def _get(self, model: str, *, timeout_s: float, retries: int) -> PlatformChat | None:
        client = parse_client(self._settings.chat_client)
        if client is None or not model:
            return None
        thinking_tokens = self._settings.chat_thinking_tokens
        key = (client, model, timeout_s, retries, thinking_tokens)
        chat = self._chats.get(key)
        if chat is None:
            chat = self._chats[key] = PlatformChat(
                self._gateway,
                self._keys,
                client,
                model,
                timeout_s=timeout_s,
                max_retries=retries,
                thinking_tokens=thinking_tokens,
            )
        return chat

    async def aclose(self) -> None:
        for chat in self._chats.values():
            await chat.aclose()
        self._chats.clear()
