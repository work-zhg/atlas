from __future__ import annotations

import asyncio
import logging
from collections import defaultdict
from collections.abc import Awaitable, Callable, Generator
from typing import Any

import httpx2

logger = logging.getLogger(__name__)

__all__ = ["KeyAuth", "SegmentSessions"]


class KeyAuth(httpx2.Auth):
    def __init__(self, key: str) -> None:
        self.key = key

    def auth_flow(self, request: httpx2.Request) -> Generator[httpx2.Request, Any]:
        request.headers["Authorization"] = f"Bearer {self.key}"
        yield request


KeyFetcher = Callable[[], Awaitable[str | None]]


class SegmentSessions:
    def __init__(self, *, auth: KeyAuth | None = None, fetch_key: KeyFetcher | None = None) -> None:
        self.auth = auth
        self._fetch_key = fetch_key
        self._clients: dict[str, Any] = {}
        self._held: set[str] = set()
        self._locks: defaultdict[str, asyncio.Lock] = defaultdict(asyncio.Lock)
        self._blocked: dict[tuple[str | None, str | None], str] = {}

    def register(self, server: str, client: Any) -> None:
        self._clients[server] = client

    async def hold(self, server: str) -> None:
        if server in self._held:
            return
        async with self._locks[server]:
            if server in self._held:
                return
            await self._clients[server].__aenter__()
            self._held.add(server)

    async def reset(self, server: str) -> None:
        async with self._locks[server]:
            client = self._clients.get(server)
            self._held.discard(server)
            if client is not None:
                await client.close()

    async def refresh_key(self) -> bool:
        if self.auth is None or self._fetch_key is None:
            return False
        fresh = await self._fetch_key()
        if fresh is None or fresh == self.auth.key:
            return False
        self.auth.key = fresh
        return True

    def block(self, server: str | None, tool: str | None, message: str) -> None:
        self._blocked[(server, tool)] = message

    def blocked(self, server: str, tool: str) -> str | None:
        return (
            self._blocked.get((None, None))
            or self._blocked.get((server, None))
            or self._blocked.get((server, tool))
        )

    async def aclose(self) -> None:
        for server in sorted(self._held):
            try:
                await self._clients[server].close()
            except Exception:
                logger.warning("关闭 MCP 会话失败 server=%s", server, exc_info=True)
        self._held.clear()
