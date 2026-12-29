from __future__ import annotations

import logging
from typing import Any

import httpx
from atlas_servicekit import ErrorBody
from fastapi import Request
from fastapi.responses import Response, StreamingResponse
from starlette.background import BackgroundTask

from .binding import SessionBinding, SessionGrant, SessionToken, Upstream
from .i18n import t
from .settings import GatewaySettings
from .store import BindingStore

__all__ = ["CapabilityProxy", "HeaderPolicy", "SessionRegistry", "StreamForwarder"]

logger = logging.getLogger(__name__)


class SessionRegistry:
    def __init__(self, store: BindingStore, settings: GatewaySettings) -> None:
        self._store = store
        self._settings = settings

    def endpoint(self, upstream_id: str) -> str:
        return f"{self._settings.public_url.rstrip('/')}/u/{upstream_id}"

    async def register(
        self,
        thread: str,
        *,
        device: str,
        owner: str,
        launch: dict[str, Any],
        upstreams: list[Upstream],
    ) -> SessionGrant:
        binding = await self._store.by_thread(thread)
        if binding is None or not binding.same_place(device, owner):
            if binding is not None:
                await self._store.delete(thread)
            binding = SessionBinding(thread, device, owner, SessionToken.issue())
        binding.refresh(launch, upstreams)
        await self._store.save(binding)
        return SessionGrant(
            binding.token.value, {uid: self.endpoint(uid) for uid in binding.upstreams}
        )

    async def get(self, thread: str) -> SessionBinding | None:
        return await self._store.by_thread(thread)

    async def revoke(self, thread: str) -> None:
        await self._store.delete(thread)

    async def revoke_device(self, device: str) -> list[str]:
        threads = await self._store.threads_of(device)
        await self._store.delete(*threads)
        return threads


class HeaderPolicy:
    STRIP = frozenset(
        {
            "authorization",
            "x-api-key",
            "proxy-authorization",
            "cookie",
            "x-uid",
            "x-auth-uid",
            "x-tenant-id",
            "x-caller-app",
            "x-knowledge-token",
            "x-atlas-knowledge-token",
            "host",
            "content-length",
            "connection",
            "keep-alive",
            "proxy-connection",
            "te",
            "trailer",
            "transfer-encoding",
            "upgrade",
        }
    )
    STRIP_BACK = frozenset({"connection", "keep-alive", "transfer-encoding", "content-length"})

    @classmethod
    def outbound(cls, incoming: Any, upstream: Upstream) -> dict[str, str]:
        headers = {k: v for k, v in incoming.items() if k.lower() not in cls.STRIP}
        headers.update(upstream.headers)
        return headers

    @classmethod
    def back(cls, headers: httpx.Headers) -> dict[str, str]:
        return {k: v for k, v in headers.items() if k.lower() not in cls.STRIP_BACK}


def _bearer(request: Request) -> str | None:
    auth = request.headers.get("authorization", "")
    scheme, _, value = auth.partition(" ")
    if scheme.lower() == "bearer" and value.strip():
        return value.strip()
    key = request.headers.get("x-api-key", "").strip()
    return key or None


class StreamForwarder:
    def __init__(self, client: httpx.AsyncClient) -> None:
        self._client = client

    async def forward(
        self, request: Request, url: str, headers: dict[str, str]
    ) -> StreamingResponse:
        outbound = self._client.build_request(
            request.method, url, headers=headers, content=request.stream()
        )
        resp = await self._client.send(outbound, stream=True)
        return StreamingResponse(
            resp.aiter_raw(),
            status_code=resp.status_code,
            headers=HeaderPolicy.back(resp.headers),
            background=BackgroundTask(resp.aclose),
        )


class CapabilityProxy:
    def __init__(self, store: BindingStore, client: httpx.AsyncClient) -> None:
        self._store = store
        self._forwarder = StreamForwarder(client)

    async def handle(self, request: Request, upstream_id: str, path: str) -> Response:
        token = _bearer(request)
        if token is None:
            return _error(401, "UNAUTHORIZED", t("session.noToken"))
        binding = await self._store.by_token(SessionToken(token).hash)
        if binding is None:
            return _error(401, "UNAUTHORIZED", t("session.badToken"))
        upstream = binding.upstream(upstream_id)
        if upstream is None:
            return _error(404, "NOT_FOUND", t("session.noUpstream", upstream_id=upstream_id))
        if path and not _sent_as_is(path):
            return _error(400, "BAD_PATH", t("session.badPath"))
        await self._store.touch(binding)
        target = upstream.url if not path else upstream.url.rstrip("/") + "/" + path
        if request.url.query:
            target += "?" + request.url.query
        headers = HeaderPolicy.outbound(request.headers, upstream)
        try:
            return await self._forwarder.forward(request, target, headers)
        except httpx.HTTPError as exc:
            logger.warning("能力代理连不上上游 %s：%s", upstream_id, exc)
            return _error(502, "UPSTREAM_UNREACHABLE", t("session.upstreamDown"))


def _sent_as_is(path: str) -> bool:
    try:
        url = httpx.URL(f"http://upstream/{path}")
    except httpx.InvalidURL:
        return False
    return url.path == f"/{path}" and not url.query and not url.fragment


def _error(status: int, code: str, message: str) -> Response:
    return ErrorBody.new(code, message).response(status)
