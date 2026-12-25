from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable, Sequence
from typing import Any

from langchain.agents.middleware import AgentMiddleware
from langchain_core.messages import AIMessage, BaseMessage, RemoveMessage
from langgraph.graph.message import REMOVE_ALL_MESSAGES

from atlas_engine.kernel.context._text import emit, estimate_tokens, plain_text
from atlas_engine.kernel.context.budget import ContextBudget, Level, composition
from atlas_engine.kernel.context.clearing import ResultClearing
from atlas_engine.kernel.context.compactor import Compactor
from atlas_engine.kernel.context.images import ImageLimit
from atlas_engine.kernel.context.offload import ResultOffloader
from atlas_engine.kernel.context.recovery import CallRecovery
from atlas_engine.kernel.context.reminders import Reminders
from atlas_engine.kernel.tokens import estimate_text

logger = logging.getLogger(__name__)

__all__ = ["ContextMiddleware"]

_REMINDER_BUDGET_WITHOUT_WINDOW = 4_000


class ContextMiddleware(AgentMiddleware):
    def __init__(
        self,
        *,
        offloader: ResultOffloader | None = None,
        reminders: Reminders | None = None,
        budget: ContextBudget | None = None,
        clearing: ResultClearing | None = None,
        compactor: Compactor | None = None,
        recovery: CallRecovery | None = None,
        images: ImageLimit | None = None,
    ) -> None:
        super().__init__()
        if budget is None and (clearing is not None or compactor is not None):
            raise ValueError("清理和压缩按档位触发，必须同时给 ContextBudget")
        self._offloader = offloader
        self._images = images
        self._budget = budget
        self._clearing = clearing
        self._compactor = compactor
        self._recovery = recovery
        self._reminders = reminders or Reminders(
            budget_tokens=max(1_000, budget.effective // 10)
            if budget is not None
            else _REMINDER_BUDGET_WITHOUT_WINDOW
        )
        self._pending: tuple[list[BaseMessage], int] | None = None

    def _tokens(self, messages: Sequence[BaseMessage]) -> int:
        return self._budget.tokens(messages) if self._budget is not None else estimate_tokens(messages)

    async def abefore_model(self, state: Any, runtime: Any = None) -> dict[str, Any] | None:
        messages: list[BaseMessage] = list(state.get("messages") or [])
        if not messages:
            return None
        rewrite = False

        if self._pending is not None:
            compacted, old_len = self._pending
            self._pending = None
            messages = [*compacted, *messages[old_len:]]
            rewrite = True

        replaced: dict[str, BaseMessage] = {}

        def apply(updates: Sequence[BaseMessage]) -> None:
            nonlocal messages
            replaced.update({str(m.id): m for m in updates if m.id})
            messages = [replaced.get(str(m.id), m) for m in messages]

        if self._offloader is not None:
            if (offloaded := await self._offloader.on_input(messages)) is not None:
                apply([offloaded])
            apply(await self._offloader.on_batch(messages))

        if self._images is not None:
            apply(self._images.plan(messages))

        if self._budget is not None:
            tokens = self._budget.tokens(messages)

            if self._clearing is not None and (
                reason := self._clearing.due(at_clear_level=self._budget.reached(Level.CLEAR, tokens))
            ):
                plan = self._clearing.plan(messages)
                if plan:
                    ids = {str(p.id) for p in plan}
                    freed = sum(estimate_text(plain_text(m)) for m in messages if str(m.id) in ids)
                    freed -= sum(estimate_text(plain_text(p)) for p in plan)
                    apply(plan)
                    tokens = max(0, tokens - freed)
                    emit({"kind": "context.cleared", "cleared": len(plan), "tokens_freed": freed, "reason": reason})

            if (
                self._compactor is not None
                and not self._compactor.circuit_open
                and self._budget.reached(Level.COMPACT, tokens)
                and self._compactor.can_split(messages)
            ):
                messages = await self._compactor.compact(
                    messages, tokens=tokens, reason="threshold", measure=self._tokens
                )
                rewrite = True

        if rewrite:
            return {"messages": [RemoveMessage(id=REMOVE_ALL_MESSAGES), *messages]}
        if replaced:
            return {"messages": list(replaced.values())}
        return None

    async def awrap_model_call(self, request: Any, handler: Callable[[Any], Awaitable[Any]]) -> Any:
        messages = list(request.messages)
        budget = self._budget
        comp = None
        usage_note: list[tuple[str, str]] = []
        if budget is not None:
            system_text = plain_text(request.system_message) if request.system_message is not None else ""
            comp = composition(system_text=system_text, tools=list(request.tools or []),
                               messages=messages, attachment_tokens=0)  # fmt: skip
            budget.observe_overhead(comp.system + comp.tools)
            tokens, basis = budget.measure(messages)
            if budget.reached(Level.WARN, tokens):
                pct = int(tokens * 100 / budget.effective)
                usage_note.append((
                    "context_usage",
                    f"上下文已用约 {pct}%（{tokens}/{budget.effective} tokens），即将压缩。请精简输出，"
                    "优先完成当前步骤；重要的中间结果写进工作区文件，避免压缩后丢失细节。",
                ))  # fmt: skip
        else:
            tokens, basis = estimate_tokens(messages), "estimate"

        reminders = self._reminders.collect(request.state or {}, extra=usage_note)
        req = Reminders.attach(request, reminders)

        try:
            resp = await handler(req)
        except Exception as exc:
            if self._recovery is None or self._pending is not None:
                raise
            compacted = await self._recovery.shrink(exc, messages, tokens=tokens, measure=self._tokens)
            if compacted is None:
                raise
            logger.warning("模型返回上下文过长，强制压缩后重试：%s", str(exc)[:200])
            self._pending = (compacted, len(messages))
            req = Reminders.attach(request.override(messages=compacted), reminders)
            resp = await handler(req)

        ai = _last_ai(resp)
        if self._recovery is not None and (settings := self._recovery.raise_output(request, ai)):
            logger.info("输出被截断，max_tokens 提高到 %s 重试一次", settings["max_tokens"])
            resp = await handler(req.override(model_settings=settings))
            ai = _last_ai(resp)

        if budget is not None and comp is not None:
            usage = (getattr(ai, "usage_metadata", None) or {}) if ai is not None else {}
            comp.attachments = sum(estimate_text(t) for _, t in reminders)
            emit({
                "kind": "context.usage",
                "tokens": int(usage.get("input_tokens") or 0) or tokens + comp.attachments,
                "basis": "usage" if usage.get("input_tokens") else basis,
                "input_tokens": int(usage.get("input_tokens") or 0),
                "output_tokens": int(usage.get("output_tokens") or 0),
                "context_window": budget.window,
                "window_assumed": budget.window_assumed,
                "effective_window": budget.effective,
                "thresholds": budget.thresholds(),
                "composition": comp.as_dict(),
                "attachments": [n for n, _ in reminders],
                "compaction_disabled": self._compactor is None or self._compactor.circuit_open,
            })  # fmt: skip
        return resp

    async def awrap_tool_call(self, request: Any, handler: Callable[[Any], Awaitable[Any]]) -> Any:
        result = await handler(request)
        if self._offloader is None:
            return result
        return await self._offloader.on_result(result, tool_name=str(request.tool_call.get("name") or ""))


def _last_ai(resp: Any) -> AIMessage | None:
    if isinstance(resp, AIMessage):
        return resp
    for m in reversed(list(getattr(resp, "result", None) or [])):
        if isinstance(m, AIMessage):
            return m
    return None
