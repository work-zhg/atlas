"""会话登记与能力代理（c4-model/agent/devicegw/code-devicegw-capability.html）。

    SessionRegistry   Agent 服务每轮登记一个会话的真实上游和启动参数，换回会话令牌和网关上的地址
    CapabilityProxy   本机 CLI 拿会话令牌来调模型、MCP、知识库：认令牌 → 换凭据 → 流式转发
    HeaderPolicy      改请求头只写这一处
    StreamForwarder   流式转发，两个方向都不缓冲

★ 真实凭据只在这里，从不交给设备：智能体的 Key 是它所有使用者共用的，放到个人电脑上就等于交出去了。
★ 会话令牌整个 CLI 会话不变（CLI 启动时读一次），上游每轮整份覆盖：换 Key、收回授权不用重启 CLI。
★ 令牌原文存在登记里：连接器重启后要重新拉起 bridge，下一次开会话流还得把它放进启动参数。登记里本来
  就存着比它更敏感的真实凭据，二者同等保护（只在集群内的 Redis，有过期）。
"""

from __future__ import annotations

import logging
from typing import Any

import httpx
from fastapi import Request
from fastapi.responses import JSONResponse, Response, StreamingResponse
from starlette.background import BackgroundTask

from .binding import SessionBinding, SessionGrant, SessionToken, Upstream
from .settings import GatewaySettings
from .store import BindingStore

__all__ = ["CapabilityProxy", "HeaderPolicy", "SessionRegistry", "StreamForwarder"]

logger = logging.getLogger(__name__)


class SessionRegistry:
    """★ 对外地址用的时候才从 settings 读（系统参数）：改了以后，下一轮登记换成新地址。"""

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
        """登记本轮能力。没有登记（或换了设备）就生成会话令牌；有就沿用，整份覆盖上游和启动参数。"""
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
    """设备带来的认证和身份一律去掉，换上上游的真实凭据。

    身份由 Agent 服务登记时写进上游的请求头。
    """

    #: 设备不能带进来的：认证、身份、逐跳的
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
    #: 回给设备时去掉的（逐跳的；长度由流式响应重新决定）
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
    """流式转发：请求体、响应体都不缓冲 —— 模型逐字输出、MCP 的 SSE 原样实时传回；客户端断开就取消
    上游请求（响应关掉时 aclose）。"""

    def __init__(self, client: httpx.AsyncClient) -> None:
        self._client = client

    async def forward(
        self, request: Request, url: str, headers: dict[str, str]
    ) -> StreamingResponse:
        """连不上上游抛 httpx.HTTPError。"""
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
            return _error(401, "unauthorized", "缺少会话令牌")
        binding = await self._store.by_token(SessionToken(token).hash)
        if binding is None:
            return _error(401, "unauthorized", "会话令牌无效或已作废")
        upstream = binding.upstream(upstream_id)
        if upstream is None:
            return _error(404, "not_found", f"这个会话没有上游 {upstream_id}")
        if path and not _sent_as_is(path):
            # ★ httpx 会改写路径：上游地址是 …/mcp/serpapi 时，../../internal（或 ..%3f、..%23
            #   解码后的 ..? ..#）就出了这个上游的范围，带着换上的真实凭据和身份去调同一台主机上的
            #   别的接口
            return _error(400, "bad_path", "路径里不能有点段、? 或 #")
        await self._store.touch(binding)
        target = upstream.url if not path else upstream.url.rstrip("/") + "/" + path
        if request.url.query:
            target += "?" + request.url.query
        headers = HeaderPolicy.outbound(request.headers, upstream)
        try:
            return await self._forwarder.forward(request, target, headers)
        except httpx.HTTPError as exc:
            logger.warning("能力代理连不上上游 %s：%s", upstream_id, exc)
            return _error(502, "upstream_unreachable", "上游服务暂时不可用")


def _sent_as_is(path: str) -> bool:
    """httpx 会不会原样发出这个路径（path 是解码后的、不带开头的 /）。

    ★ 只认一条：发出去的路径就是收到的那个。点段被规整、? # 之后被当成查询串和片段、%2f 被当成 /，
      都是改写，一律不转发（不逐个列举危险字符）。
    """
    try:
        url = httpx.URL(f"http://upstream/{path}")
    except httpx.InvalidURL:  # 换行等控制字符
        return False
    return url.path == f"/{path}" and not url.query and not url.fragment


def _error(status: int, kind: str, message: str) -> JSONResponse:
    return JSONResponse({"error": {"kind": kind, "message": message}}, status_code=status)
