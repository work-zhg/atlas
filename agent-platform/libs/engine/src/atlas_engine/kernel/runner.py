from __future__ import annotations

import asyncio
import logging
import uuid
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, field
from typing import Any

from atlas_engine.contracts.calls import CallResult, Outcome, ToolCall
from atlas_engine.contracts.journal import JournalBroken
from atlas_engine.contracts.tools import (
    CallContext,
    NotSent,
    OnBreak,
    ToolResult,
    ToolSpec,
    running_call,
)

__all__ = ["CallRunner", "Ran"]

logger = logging.getLogger(__name__)

NO_OUTPUT = "执行完了，没有输出"
READ_TIMED_OUT = "{name} 过了 {n:g} 秒没有结果。可以重试，或者换个办法。"
CHANGE_TIMED_OUT = (
    "{name} 过了 {n:g} 秒没有回音。它可能已经做了。请先检查现在的状态，确认没有做，再重新开单。"
)
REPEATABLE_TIMED_OUT = (
    "{name} 过了 {n:g} 秒没有回音，不知道做没做成。这个操作重复做也没关系，可以直接再开一次。"
)
NOT_SENT = "连不上（{why}）。请求没有发出去，什么都没有做；已经自动再试过一次。"
READ_BROKE = "{name} 出错了（错误编号 {id}）。可以重试一次，或者换个办法。"
CHANGE_BROKE = (
    "{name} 出错了（错误编号 {id}），说不准做到哪一步了。请先检查现在的状态，再决定要不要重做。"
)
_RETRY_AFTER_S = 0.5


@dataclass(frozen=True)
class Ran:
    result: CallResult
    state: Mapping[str, Any] = field(default_factory=dict)


class CallRunner:
    def __init__(self, *, retry_after_s: float = _RETRY_AFTER_S) -> None:
        self._retry_after_s = retry_after_s

    async def run(
        self, tool: ToolSpec, call: ToolCall, args: dict[str, Any], context: CallContext
    ) -> Ran:
        return await self._guarded(tool, call, context, lambda: tool.call(**args))

    async def attach(
        self,
        tool: ToolSpec,
        call: ToolCall,
        args: dict[str, Any],
        mark: Mapping[str, Any] | None,
        context: CallContext,
    ) -> Ran | None:
        recover = tool.recover
        if recover is None:
            return None
        nothing = ToolResult("")

        async def reattach() -> ToolResult:
            return await recover(args, mark) or nothing

        ran = await self._guarded(tool, call, context, reattach, blank=nothing)
        return None if ran.result.content == "" else ran

    async def _guarded(
        self,
        tool: ToolSpec,
        call: ToolCall,
        context: CallContext,
        work: Callable[[], Awaitable[ToolResult | str]],
        *,
        blank: ToolResult | None = None,
    ) -> Ran:
        limit: asyncio.Timeout | None = None
        try:
            with running_call(context):
                async with asyncio.timeout(tool.timeout_s) as limit:
                    given = await self._sent(work)
        except JournalBroken:
            raise
        except NotSent as exc:
            text = NOT_SENT.format(why=exc.message)
            return Ran(CallResult(call.id, call.name, text, Outcome.FAILED, unreachable=True))
        except TimeoutError:
            if limit is not None and limit.expired():
                return self._timed_out(tool, call)
            return self._broke(tool, call)
        except Exception:
            return self._broke(tool, call)
        result = ToolResult(given) if isinstance(given, str) else given
        if result is blank:
            return Ran(CallResult(call.id, call.name, ""))
        return Ran(
            CallResult(
                call.id,
                call.name,
                NO_OUTPUT if _empty(result) else result.content,
                result.outcome,
                artifact=result.artifact,
                file=result.file,
            ),
            result.state,
        )

    async def _sent(self, work: Callable[[], Awaitable[ToolResult | str]]) -> ToolResult | str:
        try:
            return await work()
        except NotSent as exc:
            logger.info("请求没发出去，再试一次：%s", exc.message)
            await asyncio.sleep(self._retry_after_s)
            return await work()

    def _timed_out(self, tool: ToolSpec, call: ToolCall) -> Ran:
        if not tool.changes:
            text, outcome = READ_TIMED_OUT, Outcome.FAILED
        elif tool.on_break is OnBreak.RERUN:
            text, outcome = REPEATABLE_TIMED_OUT, Outcome.UNKNOWN
        else:
            text, outcome = CHANGE_TIMED_OUT, Outcome.UNKNOWN
        said = text.format(name=call.name, n=tool.timeout_s or 0)
        return Ran(CallResult(call.id, call.name, said, outcome, unreachable=bool(tool.server)))

    def _broke(self, tool: ToolSpec, call: ToolCall) -> Ran:
        error_id = uuid.uuid4().hex[:12]
        logger.exception("工具 %s 出了没料到的错，错误编号 %s", call.name, error_id)
        text, outcome = (
            (CHANGE_BROKE, Outcome.UNKNOWN) if tool.changes else (READ_BROKE, Outcome.FAILED)
        )
        return Ran(
            CallResult(call.id, call.name, text.format(name=call.name, id=error_id), outcome)
        )


def _empty(result: ToolResult) -> bool:
    if isinstance(result.content, str):
        return not result.content.strip()
    return not any(
        block.get("type") != "text" or str(block.get("text") or "").strip()
        for block in result.content
    )
