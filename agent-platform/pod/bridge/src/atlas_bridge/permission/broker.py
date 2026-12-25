from __future__ import annotations

import asyncio
import itertools
import logging
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any, Literal, Protocol

from atlas_host import (
    PermissionAnswer,
    PermissionAskParams,
    PermissionWithdrawParams,
    ToolCallParams,
    ToolCallResult,
    methods,
)
from pydantic import ValidationError

from ..clock import Clock, Timer
from ..upstream.ports import UpstreamOutbox

__all__ = ["AnswerPolicy", "AskScope", "ExpiryPolicy", "PermissionBroker", "tool_error"]

logger = logging.getLogger(__name__)

WithdrawReason = Literal["turn_ended", "expired", "agent_withdrew"]


class AskScope(Protocol):
    @property
    def turn_id(self) -> str: ...

    def accepting(self) -> bool: ...

    def wait_bound(self) -> tuple[float | None, float | None]: ...

    def on_pending(self, n: int) -> None: ...


class ExpiryPolicy:
    @staticmethod
    def expires_in(wait_s: float | None, deadline_left: float | None) -> float | None:
        bounds = [v for v in (wait_s, deadline_left) if v is not None]
        return min(bounds) if bounds else None

    @staticmethod
    def own_timer(wait_s: float | None, deadline_left: float | None) -> float | None:
        if wait_s is not None and (deadline_left is None or wait_s < deadline_left):
            return wait_s
        return None


class AnswerPolicy:
    @classmethod
    def from_server(cls, result: Any, error: Any, request: Any) -> dict[str, Any]:
        if error is not None:
            logger.warning("server 对权限询问回了错误，按拒绝处理：%s", error)
            return cls.reject(request)
        try:
            answer = PermissionAnswer.model_validate(result)
        except ValidationError:
            logger.warning("权限询问的答复形状不对，按拒绝处理")
            return cls.reject(request)
        if answer.option_id is None:
            return cls.reject(request)
        if all(o["optionId"] != answer.option_id for o in cls._options(request)):
            logger.warning("server 选了不存在的选项 %r，按拒绝处理", answer.option_id)
            return cls.reject(request)
        return cls._selected(answer.option_id)

    @classmethod
    def reject(cls, request: Any) -> dict[str, Any]:
        options = cls._options(request)
        for kind in ("reject_once", "reject_always"):
            for option in options:
                if option.get("kind") == kind:
                    return cls._selected(option["optionId"])
        return cls.cancelled()

    @staticmethod
    def cancelled() -> dict[str, Any]:
        return {"outcome": {"outcome": "cancelled"}}

    @staticmethod
    def _selected(option_id: str) -> dict[str, Any]:
        return {"outcome": {"outcome": "selected", "optionId": option_id}}

    @staticmethod
    def _options(request: Any) -> list[dict[str, Any]]:
        options = request.get("options") if isinstance(request, dict) else None
        if not isinstance(options, list):
            return []
        return [o for o in options if isinstance(o, dict) and isinstance(o.get("optionId"), str)]


def tool_error(text: str) -> dict[str, Any]:
    return ToolCallResult(content=text, is_error=True).to_wire()


TOOL_TURN_ENDED = "这一轮已经结束，平台工具没有结果（用户没有处理）。"


@dataclass(eq=False)
class Ask:
    ask_id: int
    scope: AskScope
    request: dict[str, Any]
    future: asyncio.Future[dict[str, Any]]
    timer: Timer | None = None
    settled: bool = field(default=False)
    kind: Literal["permission", "tool"] = "permission"


class PermissionBroker:
    def __init__(self, outbox: UpstreamOutbox, clock: Clock, *, max_pending: int = 8) -> None:
        self._outbox = outbox
        self._clock = clock
        self._max_pending = max_pending
        self._ids = itertools.count(1)
        self.asks: dict[int, Ask] = {}

    def pending(self, turn_id: str) -> int:
        return sum(1 for a in self.asks.values() if a.scope.turn_id == turn_id)

    async def handle(self, scope: AskScope | None, request: dict[str, Any]) -> dict[str, Any]:
        if scope is None:
            return AnswerPolicy.reject(request)
        if not scope.accepting():
            return AnswerPolicy.cancelled()
        if self.pending(scope.turn_id) >= self._max_pending:
            logger.warning("挂起的权限询问超过 %d 个，直接拒绝", self._max_pending)
            return AnswerPolicy.reject(request)

        loop = asyncio.get_running_loop()
        ask = Ask(next(self._ids), scope, request, loop.create_future())
        self.asks[ask.ask_id] = ask

        wait_s, deadline_left = scope.wait_bound()
        expires = ExpiryPolicy.expires_in(wait_s, deadline_left)
        if (own := ExpiryPolicy.own_timer(wait_s, deadline_left)) is not None:
            ask.timer = Timer(self._clock, lambda: self._expire(ask), name=f"ask-{ask.ask_id}")
            ask.timer.start(own)

        scope.on_pending(self.pending(scope.turn_id))
        expires_at = None if expires is None else datetime.now(UTC) + timedelta(seconds=expires)
        self._outbox.put_request(
            methods.PERMISSION_ASK,
            lambda seq: PermissionAskParams(
                seq=seq,
                turn_id=scope.turn_id,
                request=request,
                expires_at=expires_at,
                expires_in_s=expires,
            ),
            request_id=ask.ask_id,
        )
        try:
            return await ask.future
        except asyncio.CancelledError:
            self._settle(ask, None, withdraw="agent_withdrew")
            raise

    async def call_tool(
        self, scope: AskScope | None, name: str, arguments: dict[str, Any], call_id: str
    ) -> dict[str, Any]:
        if scope is None or not scope.accepting():
            return tool_error("现在没有进行中的一轮，平台工具用不了。")
        if self.pending(scope.turn_id) >= self._max_pending:
            return tool_error("等人处理的事项太多了，先等前面的处理完。")
        loop = asyncio.get_running_loop()
        ask = Ask(next(self._ids), scope, {"name": name}, loop.create_future(), kind="tool")
        self.asks[ask.ask_id] = ask
        scope.on_pending(self.pending(scope.turn_id))
        self._outbox.put_request(
            methods.TOOL_CALL,
            lambda seq: ToolCallParams(
                seq=seq, turn_id=scope.turn_id, name=name, arguments=arguments, call_id=call_id
            ),
            request_id=ask.ask_id,
        )
        try:
            return await ask.future
        except asyncio.CancelledError:
            self._settle(ask, None, withdraw="agent_withdrew")
            raise

    def on_answer(self, ask_id: int, result: Any = None, error: Any = None) -> None:
        ask = self.asks.get(ask_id)
        if ask is None:
            logger.info("忽略询问 %d 的迟到答复", ask_id)
            return
        self._settle(ask, self._translate(ask, result, error))

    def _translate(self, ask: Ask, result: Any, error: Any) -> dict[str, Any]:
        if ask.kind == "tool":
            return self._tool_result(ask, result, error)
        return AnswerPolicy.from_server(result, error, ask.request)

    @staticmethod
    def _tool_result(ask: Ask, result: Any, error: Any) -> dict[str, Any]:
        if error is not None:
            message = error.get("message") if isinstance(error, dict) else error
            logger.warning("server 对平台工具调用 %d 回了错误：%s", ask.ask_id, error)
            return tool_error(f"平台处理这次调用时出错了：{message}")
        try:
            return ToolCallResult.model_validate(result).to_wire()
        except ValidationError:
            logger.warning("平台工具调用 %d 的答复形状不对", ask.ask_id)
            return tool_error("平台的答复形状不对，这次调用没有结果。")

    def settle_all(self, turn_id: str) -> None:
        for ask in [a for a in self.asks.values() if a.scope.turn_id == turn_id]:
            ended = tool_error(TOOL_TURN_ENDED) if ask.kind == "tool" else AnswerPolicy.cancelled()
            self._settle(ask, ended, withdraw="turn_ended", notify_turn=False)

    def _expire(self, ask: Ask) -> None:
        self._settle(ask, AnswerPolicy.reject(ask.request), withdraw="expired")

    def _settle(
        self,
        ask: Ask,
        result: dict[str, Any] | None,
        *,
        withdraw: WithdrawReason | None = None,
        notify_turn: bool = True,
    ) -> None:
        if ask.settled:
            return
        ask.settled = True
        del self.asks[ask.ask_id]
        self._outbox.answered(ask.ask_id)
        if ask.timer is not None:
            ask.timer.stop()
        if result is not None and not ask.future.done():
            ask.future.set_result(result)
        if withdraw is not None:
            self._outbox.put_notification(
                methods.PERMISSION_WITHDRAW,
                lambda seq: PermissionWithdrawParams(seq=seq, ask_id=ask.ask_id, reason=withdraw),
                kind="control",
            )
        if notify_turn:
            ask.scope.on_pending(self.pending(ask.scope.turn_id))
