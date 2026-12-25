from __future__ import annotations

import asyncio
import hmac
import logging
from http import HTTPStatus

from atlas_host import HEADER_SESSION, LEGACY_HEADER_SESSION, SUBPROTOCOL_V1, CloseCode
from websockets.asyncio.server import Server, ServerConnection, serve
from websockets.datastructures import Headers
from websockets.http11 import Request, Response

from .connection import UpstreamConnection
from .outbox import Outbox
from .ports import SessionCommands

__all__ = ["UpstreamServer"]

logger = logging.getLogger(__name__)

PATH = "/host"


class UpstreamServer:
    def __init__(
        self,
        host: SessionCommands,
        outbox: Outbox,
        *,
        token: str,
        session_id: str,
        listen_host: str,
        listen_port: int,
        max_message_bytes: int = 32 * 1024 * 1024,
    ) -> None:
        self._host = host
        self._outbox = outbox
        self._token = token.encode()
        self._session_id = session_id
        self._listen = (listen_host, listen_port)
        self._max_message_bytes = max_message_bytes
        self._server: Server | None = None
        self.current: UpstreamConnection | None = None

    @property
    def port(self) -> int:
        assert self._server is not None
        return next(iter(self._server.sockets)).getsockname()[1]

    async def start(self) -> None:
        self._server = await serve(
            self._handler,
            *self._listen,
            subprotocols=[SUBPROTOCOL_V1],  # type: ignore[list-item]
            process_request=self._process_request,
            compression=None,
            max_size=self._max_message_bytes,
            server_header=None,
        )
        logger.info("上游端口已监听：%s:%d", self._listen[0], self.port)

    async def stop(self, code: int = CloseCode.GOING_AWAY, reason: str = "") -> None:
        if self.current is not None:
            await self.current.close(code, reason)
        if self._server is not None:
            self._server.close()
            await self._server.wait_closed()

    def _process_request(self, conn: ServerConnection, request: Request) -> Response | None:
        path = request.path.split("?", 1)[0]
        if path == "/healthz":
            return self._probe(conn, HTTPStatus.OK, "ok")
        if path == "/readyz":
            ready, phase = self._host.readiness()
            status = HTTPStatus.OK if ready else HTTPStatus.SERVICE_UNAVAILABLE
            return self._probe(conn, status, phase)
        if path != PATH:
            return conn.respond(HTTPStatus.NOT_FOUND, "not found\n")

        headers = request.headers
        if not self._token_ok(headers):
            logger.warning("上游握手鉴权失败，来源 %s", conn.remote_address)
            return conn.respond(HTTPStatus.UNAUTHORIZED, "unauthorized\n")
        session = headers.get(HEADER_SESSION) or headers.get(LEGACY_HEADER_SESSION)
        if session != self._session_id:
            logger.warning("上游握手的会话不匹配：%r", session)
            return conn.respond(HTTPStatus.FORBIDDEN, "session mismatch\n")
        offered = [
            p.strip()
            for value in headers.get_all("Sec-WebSocket-Protocol")
            for p in value.split(",")
        ]
        if SUBPROTOCOL_V1 not in offered:
            return conn.respond(HTTPStatus.UPGRADE_REQUIRED, f"supported: {SUBPROTOCOL_V1}\n")
        return None

    def _probe(self, conn: ServerConnection, status: HTTPStatus, text: str) -> Response:
        resp = conn.respond(status, f"{text}\n")
        resp.headers[HEADER_SESSION] = self._session_id
        return resp

    def _token_ok(self, headers: Headers) -> bool:
        auth = headers.get("Authorization", "")
        scheme, _, token = auth.partition(" ")
        if scheme.lower() != "bearer" or not token:
            return False
        return hmac.compare_digest(token.strip().encode(), self._token)

    async def _handler(self, ws: ServerConnection) -> None:
        conn = UpstreamConnection(ws, self._host, self._outbox)
        if self._host.ended.is_set():
            await conn.close(CloseCode.SESSION_GONE, "session ended")
            return
        previous, self.current = self.current, conn
        if previous is not None:
            logger.info("新的上游连接取代了旧连接")
            asyncio.create_task(previous.close(CloseCode.SUPERSEDED, "superseded"))  # noqa: RUF006
        self._outbox.bind(conn)
        self._host.upstream_changed(True)
        logger.info("上游已连接：%s", conn.remote)
        try:
            await conn.run()
        finally:
            if self.current is conn:
                self.current = None
                self._outbox.bind(None)
                self._host.upstream_changed(False)
            logger.info("上游连接断开：%s", conn.remote)

    async def close_current(self, code: int, reason: str) -> None:
        if self.current is not None:
            await self.current.close(code, reason)

    async def close_current_after_drain(self, code: int, reason: str) -> None:
        if self.current is not None:
            await self.current.close_after_drain(code, reason)
