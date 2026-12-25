from __future__ import annotations

import asyncio
import contextlib
import logging
from collections.abc import Coroutine
from typing import Any, Protocol

from atlas_host import (
    CancelCause,
    Cancelled,
    Completed,
    ErrorInfo,
    FailCause,
    Failed,
    ModeState,
    Outcome,
    TurnLimits,
    TurnState,
    TurnStateParams,
    TurnStats,
    methods,
)
from atlas_jsonrpc import ChannelClosed, RpcFault

from ..cli.client import AcpClient
from ..clock import Clock, Timer
from ..upstream.ports import UpstreamOutbox
from .progress import ProgressTracker

__all__ = ["Turn", "TurnOwner"]

logger = logging.getLogger(__name__)


class TurnOwner(Protocol):
    def settle_permissions(self, turn_id: str) -> None: ...

    def turn_ended(self, turn: Turn) -> None: ...


class Turn:
    def __init__(
        self,
        turn_id: str,
        *,
        prompt: list[dict[str, Any]],
        trace: str | None,
        limits: TurnLimits,
        agent_session_id: str,
        client: AcpClient,
        outbox: UpstreamOutbox,
        clock: Clock,
        owner: TurnOwner,
        cancel_grace_s: float,
        mode: ModeState | None = None,
    ) -> None:
        assert limits.is_complete(), "Turn 需要合并后的静默阈值"
        self.turn_id = turn_id
        self._prompt = prompt
        self._trace = trace
        self._limits = limits
        self._session_id = agent_session_id
        self._client = client
        self._outbox = outbox
        self._clock = clock
        self._owner = owner
        self._cancel_grace_s = cancel_grace_s
        self._mode = mode

        self.state: TurnState | None = None
        self.outcome: Outcome | None = None
        self.stats: TurnStats | None = None
        self.cancel_cause: CancelCause | None = None
        self.progress = ProgressTracker(idle_s=limits.idle_s, tool_idle_s=limits.tool_idle_s)  # type: ignore[arg-type]
        self.done = asyncio.Event()

        self._deadline = Timer(clock, self._on_deadline, name=f"{turn_id}:deadline")
        self._idle = Timer(clock, self._on_idle, name=f"{turn_id}:idle")
        self._grace = Timer(clock, self._on_cancel_grace, name=f"{turn_id}:cancel-grace")
        self._reconnect = Timer(clock, self._on_reconnect_window, name=f"{turn_id}:reconnect")

        self._started_at = 0.0
        self._awaiting_since: float | None = None
        self._awaiting_total = 0.0
        self._tasks: set[asyncio.Task[Any]] = set()

    @property
    def ended(self) -> bool:
        return self.state is TurnState.ENDED

    @property
    def limits(self) -> TurnLimits:
        return self._limits

    @property
    def deadline_remaining(self) -> float | None:
        return self._deadline.remaining

    async def start(self) -> None:
        assert self.state is None, "一轮只能开始一次"
        self.state = TurnState.RUNNING
        self._started_at = self._clock.now()
        self._emit_state(mode=self._mode)
        if self._limits.deadline_s is not None:
            self._deadline.start(self._limits.deadline_s)
        self._idle.start(self.progress.idle_threshold)
        try:
            future = await self._client.start_prompt(
                self._session_id, self._prompt, trace=self._trace
            )
        except ChannelClosed:
            self._finish(Failed(cause=FailCause.AGENT_EXITED))
            return
        future.add_done_callback(self._on_prompt_done)

    def on_update(self, raw: dict[str, Any]) -> None:
        if self.ended:
            return
        self.progress.observe(raw)
        if self.state is TurnState.RUNNING:
            self._idle.reset(self.progress.idle_threshold)

    def accepting(self) -> bool:
        return self.state not in (TurnState.CANCELLING, TurnState.ENDED)

    def wait_bound(self) -> tuple[float | None, float | None]:
        return self._limits.permission_wait_s, self._deadline.remaining

    def on_pending(self, pending: int) -> None:
        if self.state is TurnState.RUNNING and pending > 0:
            self.state = TurnState.AWAITING_PERMISSION
            self._awaiting_since = self._clock.now()
            self._idle.pause()
            self._emit_state()
        elif self.state is TurnState.AWAITING_PERMISSION and pending == 0:
            self._stop_awaiting()
            self.state = TurnState.RUNNING
            self._idle.reset(self.progress.idle_threshold)
            self._emit_state()

    def reject(self, cause: FailCause, error: ErrorInfo | None = None) -> None:
        assert self.state is None, "只能在开始之前拒绝"
        self._started_at = self._clock.now()
        self._finish(Failed(cause=cause, error=error))

    def fail(self, cause: FailCause, error: ErrorInfo | None = None) -> None:
        self._finish(Failed(cause=cause, error=error))

    def begin_cancel(self, cause: CancelCause) -> None:
        if self.state in (None, TurnState.CANCELLING, TurnState.ENDED):
            return
        self._stop_awaiting()
        self.state = TurnState.CANCELLING
        self.cancel_cause = cause
        self._deadline.stop()
        self._idle.stop()
        self._emit_state()
        self._owner.settle_permissions(self.turn_id)
        self._spawn(self._client.cancel(self._session_id))
        self._grace.start(self._cancel_grace_s)

    def on_upstream(self, connected: bool) -> None:
        if connected:
            self._reconnect.stop()
        elif not self.ended and self._limits.reconnect_window_s is not None:
            self._reconnect.start(self._limits.reconnect_window_s)

    def _on_reconnect_window(self) -> None:
        logger.warning("上游在重连窗口内没有回来，取消这一轮")
        self.begin_cancel(CancelCause.UPSTREAM_LOST)

    def _on_deadline(self) -> None:
        self.begin_cancel(CancelCause.DEADLINE)

    def _on_idle(self) -> None:
        self.begin_cancel(CancelCause.IDLE)

    def _on_cancel_grace(self) -> None:
        self._finish(Failed(cause=FailCause.CANCEL_UNANSWERED))

    def _on_prompt_done(self, future: asyncio.Future[Any]) -> None:
        if self.ended:
            return
        if future.cancelled():
            self._finish(Failed(cause=FailCause.AGENT_EXITED))
            return
        exc = future.exception()
        if isinstance(exc, RpcFault):
            if self.state is TurnState.CANCELLING:
                logger.warning("agent 取消时回了错误：%s", exc, extra={"turn": self.turn_id})
                self._finish(Cancelled(cause=self.cancel_cause))  # type: ignore[arg-type]
            else:
                error = ErrorInfo(cause=FailCause.AGENT_ERROR, acp=exc.to_json())
                self._finish(Failed(cause=FailCause.AGENT_ERROR, error=error))
            return
        if exc is not None:
            self._finish(Failed(cause=FailCause.AGENT_EXITED))
            return
        result = future.result()
        stop = result.get("stopReason") if isinstance(result, dict) else None
        if not isinstance(stop, str):
            error = ErrorInfo(cause="invalid_response", detail="prompt 响应缺少 stopReason")
            self._finish(Failed(cause=FailCause.AGENT_ERROR, error=error))
        elif stop == "cancelled" and self.state is TurnState.CANCELLING:
            self._finish(Cancelled(cause=self.cancel_cause, response=result))  # type: ignore[arg-type]
        else:
            self._finish(Completed(stop_reason=stop, response=result))

    def _finish(self, outcome: Outcome) -> None:
        if self.ended:
            return
        self._stop_awaiting()
        for timer in (self._deadline, self._idle, self._grace, self._reconnect):
            timer.stop()
        self._owner.settle_permissions(self.turn_id)
        self.state = TurnState.ENDED
        self.outcome = outcome
        self.stats = TurnStats(
            elapsed_s=max(0.0, self._clock.now() - self._started_at),
            awaiting_permission_s=self._awaiting_total,
        )
        self._emit_state()
        self.done.set()
        self._owner.turn_ended(self)

    def _stop_awaiting(self) -> None:
        if self._awaiting_since is not None:
            self._awaiting_total += self._clock.now() - self._awaiting_since
            self._awaiting_since = None

    def _emit_state(self, mode: ModeState | None = None) -> None:
        state, outcome, stats = self.state, self.outcome, self.stats
        assert state is not None
        self._outbox.put_notification(
            methods.TURN_STATE,
            lambda seq: TurnStateParams(
                seq=seq, turn_id=self.turn_id, state=state, outcome=outcome, stats=stats, mode=mode
            ),
            kind="control",
        )

    def _spawn(self, coro: Coroutine[Any, Any, Any]) -> None:
        task = asyncio.create_task(self._quiet(coro))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    @staticmethod
    async def _quiet(coro: Coroutine[Any, Any, Any]) -> None:
        with contextlib.suppress(ChannelClosed):
            await coro
