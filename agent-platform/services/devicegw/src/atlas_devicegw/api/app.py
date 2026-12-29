from __future__ import annotations

import hmac
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any, TypedDict

import httpx
from atlas_appconfig import ConfigRoutes, ConfigScope
from atlas_lifecycle import Drain
from atlas_opsapi.guard import OpsGuard
from atlas_redis import RedisConfig, RedisRuntime
from atlas_servicekit import ErrorBody, ServiceParams, install, internal_client
from fastapi import Depends, FastAPI, HTTPException, Request, WebSocket
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field

from ..binding import SessionGrantOut, Upstream
from ..capability import CapabilityProxy, SessionRegistry
from ..errors import CATALOG
from ..i18n import t
from ..link import AuthUnavailable, DeviceAuth, LinkServer
from ..params import gateway_config, params_engine
from ..relay import BrowserRelay, FileRelay, FileRequest, HostRelay, ViewRelay
from ..settings import GatewaySettings, get_settings
from ..store import BindingStore, PresenceRow, PresenceTable

__all__ = ["create_app"]

PRESENCE_BATCH_MAX = 500

_METHODS = ["GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"]


class PairIn(BaseModel):
    code: str = Field(min_length=4, max_length=32)
    report: dict[str, Any] = Field(default_factory=dict)


class UpstreamIn(BaseModel):
    id: str = Field(min_length=1, max_length=32)
    kind: str = ""
    url: str
    headers: dict[str, str] = Field(default_factory=dict)


class RegisterIn(BaseModel):
    device: str
    owner: str
    launch: dict[str, Any]
    upstreams: list[UpstreamIn] = Field(default_factory=list)


class PresenceIn(BaseModel):
    devices: list[str] = Field(min_length=1, max_length=PRESENCE_BATCH_MAX)


class DisconnectIn(BaseModel):
    reason: str = ""


_BROWSER_OPS = r"^(takeover\.open|takeover\.close|clipboard\.set|clipboard\.get|status)$"


class BrowserIn(BaseModel):
    op: str = Field(pattern=_BROWSER_OPS)
    thread: str = ""
    screen: str = ""
    takeover: str = ""
    url: str = ""
    text: str | None = None


class PairedOut(TypedDict):
    """配对成功：设备是谁的、叫什么，和设备令牌（原文只给这一次，连接器自己存好）。"""

    device_uuid: str
    owner_uuid: str
    tenant_uuid: str
    name: str
    token: str


class PresenceListOut(TypedDict):
    data: list[PresenceRow]


class DisconnectedOut(TypedDict):
    disconnected: bool
    sessions: list[str]


def create_app(
    settings: GatewaySettings | None = None,
    *,
    redis: Any | None = None,
    agent_transport: httpx.AsyncBaseTransport | None = None,
    proxy_transport: httpx.AsyncBaseTransport | None = None,
    live_params: bool = True,
) -> FastAPI:
    settings = settings or get_settings()
    drain = Drain()
    engine = params_engine(settings)
    config = gateway_config(engine)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        live: ServiceParams | None = None
        if live_params:
            await config.register()
            live = ServiceParams(settings, config)
            await live.start()
        app.state.live = live
        redis_rt: RedisRuntime | None = None
        if redis is None:
            redis_rt = RedisRuntime(
                RedisConfig(url=settings.redis_url, service="devicegw", login=settings.redis_login)
            )
            r: Any = redis_rt.commands
            scripts = redis_rt.scripts
        else:
            r = redis
            scripts = None
        agent_client = internal_client("agent", timeout=10.0, transport=agent_transport)
        proxy_client = httpx.AsyncClient(
            timeout=httpx.Timeout(None, connect=settings.proxy_connect_timeout_s),
            transport=proxy_transport,
            trust_env=False,
        )
        bindings = BindingStore(r, settings.binding_ttl_s)
        registry = SessionRegistry(bindings, settings)
        links = LinkServer(
            PresenceTable(r, settings.presence_ttl_s, scripts=scripts),
            DeviceAuth(settings, agent_client),
            settings,
        )
        app.state.links = links
        app.state.registry = registry
        app.state.host = HostRelay(links, registry, internal_token=settings.internal_token)
        app.state.files = FileRelay(links)
        app.state.browser = BrowserRelay(links)
        app.state.view = ViewRelay(links, internal_token=settings.internal_token)
        app.state.proxy = CapabilityProxy(bindings, proxy_client)
        try:
            async with drain.running():
                yield
        finally:
            await agent_client.aclose()
            await proxy_client.aclose()
            if redis_rt is not None:
                await redis_rt.aclose()
            if live is not None:
                await live.stop()
            await engine.dispose()

    app = FastAPI(title="Atlas device gateway", lifespan=lifespan)

    drain.mount(app)

    @app.post("/pair", response_model=PairedOut)
    async def pair(body: PairIn, request: Request) -> Response:
        try:
            issued = await request.app.state.links.pair(body.code.strip().upper(), body.report)
        except AuthUnavailable:
            return ErrorBody.new("UNAVAILABLE", t("platform.unavailable")).response(503)
        if issued is None:
            refused = t("pair.badCode")
            return ErrorBody.new("INVALID_CODE", refused).response(400)
        return JSONResponse(issued)

    @app.websocket("/connect")
    async def connect(ws: WebSocket) -> None:
        await ws.app.state.links.accept(ws)

    @app.api_route("/u/{upstream_id}", methods=_METHODS, include_in_schema=False)
    async def proxy_root(upstream_id: str, request: Request) -> Response:
        return await request.app.state.proxy.handle(request, upstream_id, "")

    @app.api_route("/u/{upstream_id}/{path:path}", methods=_METHODS, include_in_schema=False)
    async def proxy(upstream_id: str, path: str, request: Request) -> Response:
        return await request.app.state.proxy.handle(request, upstream_id, path)

    def internal_only(request: Request) -> None:
        token = settings.internal_token
        given = request.headers.get("authorization", "").removeprefix("Bearer ").strip()
        if token and not hmac.compare_digest(given.encode(), token.encode()):
            raise HTTPException(401, t("access.badServiceToken"))

    internal = [Depends(internal_only)]

    @app.post("/internal/presence", dependencies=internal)
    async def presence(body: PresenceIn, request: Request) -> PresenceListOut:
        found = await request.app.state.links.presence(body.devices)
        return {"data": [p.to_json() for p in found.values()]}

    @app.get("/internal/presence/{device}", dependencies=internal, response_model=PresenceRow)
    async def presence_one(device: str, request: Request) -> Response:
        """上一版 Agent 服务还在用（滚动发布时新旧同时在跑）：下一版删。"""
        found = await request.app.state.links.presence([device])
        if device not in found:
            return ErrorBody.new("DEVICE_OFFLINE", t("device.offline")).response(404)
        return JSONResponse(found[device].to_json())

    @app.post("/internal/devices/{device}/disconnect", dependencies=internal)
    async def disconnect(device: str, body: DisconnectIn, request: Request) -> DisconnectedOut:
        sessions = await request.app.state.registry.revoke_device(device)
        dropped = await request.app.state.links.disconnect(device, body.reason)
        return {"disconnected": dropped, "sessions": sessions}

    @app.put("/internal/sessions/{thread}", dependencies=internal)
    async def register(thread: str, body: RegisterIn, request: Request) -> SessionGrantOut:
        registry: SessionRegistry = request.app.state.registry
        grant = await registry.register(
            thread,
            device=body.device,
            owner=body.owner,
            launch=body.launch,
            upstreams=[Upstream(u.id, u.url, u.kind, u.headers) for u in body.upstreams],
        )
        return grant.to_json()

    @app.delete("/internal/sessions/{thread}", status_code=204, dependencies=internal)
    async def revoke(thread: str, request: Request) -> Response:
        await request.app.state.registry.revoke(thread)
        return Response(status_code=204)

    @app.websocket("/internal/host/{thread}")
    async def host(ws: WebSocket, thread: str) -> None:
        await ws.app.state.host.serve(ws, thread)

    @app.post("/internal/files/{device}", dependencies=internal, response_class=Response)
    async def files(device: str, body: FileRequest, request: Request) -> Response:
        return await request.app.state.files.request(device, body)

    @app.post("/internal/browser/{device}", dependencies=internal, response_class=Response)
    async def browser(device: str, body: BrowserIn, request: Request) -> Response:
        payload = body.model_dump(exclude_none=True)
        return await request.app.state.browser.request(device, payload)

    @app.websocket("/internal/view/{device}")
    async def view(ws: WebSocket, device: str, thread: str = "", screen: str = "") -> None:
        await ws.app.state.view.serve(ws, device, thread, screen)

    ops_key = settings.ops_api_key.get_secret_value() if settings.ops_api_key else None
    app.include_router(
        ConfigRoutes(
            config, OpsGuard(ops_key), scope=ConfigScope.SYSTEM, prefix="/ops/v1/configs"
        ).router
    )

    install(app, catalog=CATALOG)
    return app
