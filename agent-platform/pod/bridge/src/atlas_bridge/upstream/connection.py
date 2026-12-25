from __future__ import annotations

import asyncio
import contextlib
import logging
from typing import Any

from atlas_host import AckParams, AttachParams, AttachResult, CloseCode, SeqRange, methods
from atlas_jsonrpc import (
    ChannelClosed,
    ErrorCode,
    InvalidFrame,
    Notification,
    Request,
    Response,
    RpcFault,
    encode,
    parse_frame,
)
from pydantic import ValidationError
from websockets.asyncio.server import ServerConnection
from websockets.exceptions import ConnectionClosed

from ..errors import BridgeError
from .dispatch import CommandDispatcher
from .outbox import Outbox
from .ports import SessionCommands

__all__ = ["UpstreamConnection"]

logger = logging.getLogger(__name__)


class UpstreamConnection:
    def __init__(self, ws: ServerConnection, host: SessionCommands, outbox: Outbox) -> None:
        self._ws = ws
        self._host = host
        self._commands = CommandDispatcher(host)
        self._outbox = outbox
        self._tasks: set[asyncio.Task[Any]] = set()
        self._send_lock = asyncio.Lock()

    @property
    def remote(self) -> Any:
        return self._ws.remote_address

    async def send_text(self, text: str) -> None:
        async with self._send_lock:
            try:
                await self._ws.send(text)
            except ConnectionClosed as exc:
                raise ChannelClosed("上游连接已关闭") from exc

    async def close(self, code: int, reason: str = "") -> None:
        with contextlib.suppress(ConnectionClosed):
            await self._ws.close(code, reason)

    async def close_after_drain(self, code: int, reason: str = "") -> None:
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(self._outbox.drained(), 5)
        await self.close(code, reason)

    async def run(self) -> None:
        with contextlib.suppress(ConnectionClosed):
            async for message in self._ws:
                self._on_message(message)

    def _on_message(self, message: str | bytes) -> None:
        try:
            frame = parse_frame(message)
        except InvalidFrame as exc:
            logger.warning("上游发来不合法的消息：%s", exc)
            if exc.reply:
                self._respond(Response(exc.request_id, error=exc.fault))
            return
        match frame:
            case Request(method=methods.SESSION_ATTACH):
                self._handle_attach(frame)
            case Request():
                self._outbox.release(self)
                self._spawn(self._handle_request(frame))
            case Notification(method=methods.SESSION_ACK, params=params):
                self._handle_ack(params)
            case Notification(method=method):
                logger.info("忽略上游通知 %s", method)
            case Response():
                self._handle_response(frame)

    async def _handle_request(self, request: Request) -> None:
        try:
            result = await self._commands.dispatch(request.method, request.params)
            response = Response(request.id, result=result)
        except RpcFault as fault:
            response = Response(request.id, error=fault)
        except Exception:
            logger.exception("处理上游请求 %s 时出错", request.method)
            response = Response(request.id, error=RpcFault(ErrorCode.INTERNAL_ERROR, "内部错误"))
        self._respond(response)
        if request.method == methods.SESSION_CLOSE and response.ok:
            await self.close_after_drain(CloseCode.SESSION_GONE, "session closed")

    def _handle_attach(self, request: Request) -> None:
        try:
            params = AttachParams.model_validate(request.params)
            state, turn = self._host.snapshot(params.bridge_instance)
        except ValidationError as exc:
            fault = RpcFault(ErrorCode.INVALID_PARAMS, "参数不合法", {"cause": "invalid_params"})
            self._outbox.release(self)
            self._respond(Response(request.id, error=fault))
            logger.warning("session.attach 参数不合法：%s", exc)
            return
        except BridgeError as exc:
            self._outbox.release(self)
            self._respond(
                Response(request.id, error=self._commands.to_fault(methods.SESSION_ATTACH, exc))
            )
            return
        resend_from, gaps = self._outbox.resend_plan(params.last_seq)
        result = AttachResult(
            state=state,
            turn=turn,
            resend_from=resend_from,
            gaps=[SeqRange(first=a, last=b) for a, b in gaps],
        )
        self._outbox.rewind(self, encode(Response(request.id, result=result.to_wire())))

    def _handle_ack(self, params: Any) -> None:
        try:
            self._outbox.ack(AckParams.model_validate(params).seq)
        except ValidationError:
            logger.warning("session.ack 参数不合法：%r", params)

    def _handle_response(self, response: Response) -> None:
        if not isinstance(response.id, int):
            logger.warning("收到 id 不认识的响应：%r", response.id)
            return
        error = response.error.to_json() if response.error is not None else None
        self._host.answer_permission(response.id, response.result, error)

    def _respond(self, response: Response) -> None:
        self._outbox.put_response(self, encode(response))

    def _spawn(self, coro: Any) -> None:
        task = asyncio.create_task(coro)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
