"""PermissionBroker：权限询问的上报、过期、撤回与兜底（Bridge 设计 §4.7 · §6.3；代码设计 §7.7）。

每个询问一个 Future：``handle`` 等它；server 答复、过期、取消、agent 撤回都只是「谁先 set_result」。

平台工具的调用（``call_tool``：CLI 在 bridge 本机 MCP 上调了 request_takeover）也是这样一件
「等人决定的事」：同一个 id 空间、同样算进挂起数（等的时候这一轮暂停静默计时）、同样随这一轮结束
撤回。区别只是答复的形状（工具结果），而且不设期限 —— 接管只由人决定。

★ 绝不自动批准（B3）：本模块不存在生成 allow 结果的分支，只有「采用 server 的选择」一条路径
  能产生允许，而且 server 选的 optionId 必须在 agent 给出的选项里。
★ agent 的反向请求永远有回应（B6）：每条路径都以 set_result 收场。
★ 询问一律放进 Outbox。上游断开时由 Outbox 缓冲、重连后补发 —— 这就是 §7.2 的「暂存」；
  重连窗口到期后取消这一轮（cause: upstream_lost），询问随取消流程回 cancelled。
"""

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
    """权限询问对「这一轮」的全部要求，由一轮实现 —— 权限询问因此不认识 Turn。"""

    @property
    def turn_id(self) -> str: ...

    def accepting(self) -> bool:
        """还收不收询问：取消中、已结束就不收（新询问直接回 cancelled，不上报）。"""
        ...

    def wait_bound(self) -> tuple[float | None, float | None]:
        """(权限等待, 截止剩余时间)，None = 不限。"""
        ...

    def on_pending(self, n: int) -> None:
        """挂起的询问数变了：0 → 有，进入等人、暂停静默计时；有 → 0，回到 running。"""
        ...


class ExpiryPolicy:
    """询问的期限。默认两项都不限：审批只由人决定，一直等到答复，或这一轮被取消、结束。"""

    @staticmethod
    def expires_in(wait_s: float | None, deadline_left: float | None) -> float | None:
        bounds = [v for v in (wait_s, deadline_left) if v is not None]
        return min(bounds) if bounds else None

    @staticmethod
    def own_timer(wait_s: float | None, deadline_left: float | None) -> float | None:
        """这次询问自己要不要计时。截止先到就不设：截止触发取消，询问随之回 cancelled（§6.3）。"""
        if wait_s is not None and (deadline_left is None or wait_s < deadline_left):
            return wait_s
        return None


class AnswerPolicy:
    """server 的答复 → ACP 的结果。

    ★ 只有「采用 server 选的、而且 agent 确实给出过的选项」一条路径能产生允许；server 回了错误、
      答复形状不对、选了不存在的选项，一律按拒绝处理。
    """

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
        """选 agent 给出的 ``reject_once``；没有则 ``reject_always``；都没有则回 cancelled。"""
        options = cls._options(request)
        for kind in ("reject_once", "reject_always"):
            for option in options:
                if option.get("kind") == kind:
                    return cls._selected(option["optionId"])
        return cls.cancelled()

    @staticmethod
    def cancelled() -> dict[str, Any]:
        """这一轮被取消时对所有挂起询问的答复（ACP 的取消义务，Bridge 设计 §6.4 ②）。"""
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
    """平台工具没有结果时给 CLI 的（ToolCallResult 的线上形态）。"""
    return ToolCallResult(content=text, is_error=True).to_wire()


#: 这一轮被取消或已结束：平台工具的调用就此作罢
TOOL_TURN_ENDED = "这一轮已经结束，平台工具没有结果（用户没有处理）。"


@dataclass(eq=False)
class Ask:
    ask_id: int
    scope: AskScope
    request: dict[str, Any]
    future: asyncio.Future[dict[str, Any]]
    timer: Timer | None = None
    settled: bool = field(default=False)
    #: permission = 权限询问；tool = 平台工具的调用
    kind: Literal["permission", "tool"] = "permission"


class PermissionBroker:
    def __init__(self, outbox: UpstreamOutbox, clock: Clock, *, max_pending: int = 8) -> None:
        self._outbox = outbox
        self._clock = clock
        self._max_pending = max_pending
        #: ask_id = 上游 JSON-RPC 请求的 id，跨连接不变（补发时沿用，§7.3）
        self._ids = itertools.count(1)
        self.asks: dict[int, Ask] = {}

    def pending(self, turn_id: str) -> int:
        return sum(1 for a in self.asks.values() if a.scope.turn_id == turn_id)

    # ------------------------------------------------------------------ 来自 agent

    async def handle(self, scope: AskScope | None, request: dict[str, Any]) -> dict[str, Any]:
        """agent 的 session/request_permission → 返回 ACP 的 RequestPermissionResponse。"""
        if scope is None:
            # 没有进行中的一轮（v2 的后台活动）：没有人会看到这次询问
            return AnswerPolicy.reject(request)
        if not scope.accepting():
            return AnswerPolicy.cancelled()  # §6.4 ④：取消期间的新询问直接回 cancelled，不上报
        if self.pending(scope.turn_id) >= self._max_pending:
            logger.warning("挂起的权限询问超过 %d 个，直接拒绝", self._max_pending)
            return AnswerPolicy.reject(request)

        loop = asyncio.get_running_loop()
        ask = Ask(next(self._ids), scope, request, loop.create_future())
        self.asks[ask.ask_id] = ask

        # ★ 默认两者都是 None：审批只由人决定，一直等到答复（或这一轮被取消、结束）
        wait_s, deadline_left = scope.wait_bound()
        expires = ExpiryPolicy.expires_in(wait_s, deadline_left)
        if (own := ExpiryPolicy.own_timer(wait_s, deadline_left)) is not None:
            ask.timer = Timer(self._clock, lambda: self._expire(ask), name=f"ask-{ask.ask_id}")
            ask.timer.start(own)

        scope.on_pending(self.pending(scope.turn_id))  # → awaiting_permission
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
            # agent 撤回了请求，或 agent 通道关闭：告诉 server 关掉审批界面
            self._settle(ask, None, withdraw="agent_withdrew")
            raise

    async def call_tool(
        self, scope: AskScope | None, name: str, arguments: dict[str, Any], call_id: str
    ) -> dict[str, Any]:
        """CLI 调了平台工具 → 返回 ToolCallResult 的线上形态。一直等，不设期限。"""
        if scope is None or not scope.accepting():
            return tool_error("现在没有进行中的一轮，平台工具用不了。")
        if self.pending(scope.turn_id) >= self._max_pending:
            return tool_error("等人处理的事项太多了，先等前面的处理完。")
        loop = asyncio.get_running_loop()
        ask = Ask(next(self._ids), scope, {"name": name}, loop.create_future(), kind="tool")
        self.asks[ask.ask_id] = ask
        scope.on_pending(self.pending(scope.turn_id))  # → 等人：暂停静默计时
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
            # CLI 那边断开了这次调用（MCP 请求被取消）：告诉 server 作废
            self._settle(ask, None, withdraw="agent_withdrew")
            raise

    # ------------------------------------------------------------------ 来自 server

    def on_answer(self, ask_id: int, result: Any = None, error: Any = None) -> None:
        """server 对 permission.ask 的响应。已有结果的询问（撤回之后才到的答复）忽略。"""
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

    # ------------------------------------------------------------------ 兜底

    def settle_all(self, turn_id: str) -> None:
        """这一轮被取消或已结束：挂起的询问全部回 cancelled，并向 server 撤回（§6.4 ②）。

        不再通知 Turn 挂起数的变化 —— 它正在取消或结束，不会回到 running。
        """
        for ask in [a for a in self.asks.values() if a.scope.turn_id == turn_id]:
            ended = tool_error(TOOL_TURN_ENDED) if ask.kind == "tool" else AnswerPolicy.cancelled()
            self._settle(ask, ended, withdraw="turn_ended", notify_turn=False)

    def _expire(self, ask: Ask) -> None:
        """到期未答复：给 agent 选拒绝，向 server 撤回，轮次回到 running（§6.3）。"""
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
        self._outbox.answered(ask.ask_id)  # 有结果了：重连后不用再补发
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
