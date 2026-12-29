from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable, Collection, Mapping
from typing import Any, Literal, NotRequired

from langchain.agents.middleware.types import AgentMiddleware, ModelRequest, ModelResponse
from langchain_core.messages import HumanMessage, ToolMessage
from langchain_core.tools import BaseTool, StructuredTool
from langgraph.types import Command
from pydantic import BaseModel, Field

from atlas_engine.contracts import ApprovalGate, ApprovalMode, ToolEffect
from atlas_engine.contracts.messages import DENIED_REASON
from atlas_engine.contracts.tool_names import INSPECT_SCREENSHOT
from atlas_engine.i18n import t
from atlas_engine.kernel.middleware.approval import (
    EXPIRED_RESULT,
    GATE_FAILED_RESULT,
    REJECTED_RESULT,
    approval_id_for,
    run_id_of,
)
from atlas_engine.kernel.middleware.ask_user import ASK_USER_QUESTION
from atlas_engine.kernel.middleware.auto_judge import AutoJudge, blocked_reason, blocked_result
from atlas_engine.kernel.middleware.suspension import SuspensionState, release_wait
from atlas_engine.kernel.middleware.tool_search import TOOL_SEARCH

logger = logging.getLogger(__name__)

__all__ = [
    "EXIT_PLAN_MODE",
    "MATRIX",
    "PLAN_BLOCKED_RESULT",
    "PLAN_REMINDER",
    "PermissionMiddleware",
    "PermissionState",
    "Verdict",
]

EXIT_PLAN_MODE = "exit_plan_mode"

PLAN_REMINDER = (
    "【当前为规划模式】只读调研，不要写文件、执行命令或委派 —— 这些调用会被拦下。"
    "弄清楚现状和需求后，用 exit_plan_mode 提交完整计划，由用户批准并选择执行方式。"
    "需求不清楚的地方，先问用户（有 ask_user_question 就用它）。"
)
PLAN_BLOCKED_RESULT = (
    "当前是规划模式，不能写文件、执行命令或委派 —— 这个调用没有执行。"
    "请先用 exit_plan_mode 提交计划，用户批准后再执行。"
)
NOT_PLANNING_RESULT = "当前不在规划模式，不需要提交计划，直接执行即可。"

Verdict = Literal["allow", "ask", "judge", "block"]
_ALLOW: Verdict = "allow"
_ASK: Verdict = "ask"
_JUDGE: Verdict = "judge"
_BLOCK: Verdict = "block"

MATRIX: dict[str, dict[ToolEffect, Verdict]] = {
    "plan": {
        ToolEffect.READ: _ALLOW, ToolEffect.PLAN: _ALLOW, ToolEffect.WRITE: _BLOCK,
        ToolEffect.EXECUTE: _BLOCK, ToolEffect.EXTERNAL: _BLOCK, ToolEffect.DELEGATE: _BLOCK,
    },
    "manual": {
        ToolEffect.READ: _ALLOW, ToolEffect.PLAN: _ALLOW, ToolEffect.WRITE: _ASK,
        ToolEffect.EXECUTE: _ASK, ToolEffect.EXTERNAL: _ASK, ToolEffect.DELEGATE: _ASK,
    },
    "auto": {
        ToolEffect.READ: _ALLOW, ToolEffect.PLAN: _ALLOW, ToolEffect.WRITE: _ALLOW,
        ToolEffect.EXECUTE: _JUDGE, ToolEffect.EXTERNAL: _JUDGE, ToolEffect.DELEGATE: _JUDGE,
    },
}  # fmt: skip

_KERNEL_TOOLS: dict[str, ToolEffect] = {
    TOOL_SEARCH: ToolEffect.READ,
    INSPECT_SCREENSHOT: ToolEffect.READ,
    EXIT_PLAN_MODE: ToolEffect.PLAN,
}

_USER_DECISION_TOOLS = frozenset({EXIT_PLAN_MODE, ASK_USER_QUESTION})

_EFFECT_LABEL = {
    ToolEffect.WRITE: t("action.write"),
    ToolEffect.EXECUTE: t("action.execute"),
    ToolEffect.EXTERNAL: t("action.external"),
    ToolEffect.DELEGATE: t("action.delegate"),
}
_MODE_LABEL = {"plan": "规划", "manual": "手动", "auto": "自动"}


class PermissionState(SuspensionState):
    approval_mode: NotRequired[str]


class _ExitPlanModeInput(BaseModel):
    plan: str = Field(
        description=(
            "完整的计划（Markdown）。用户只看这一段来决定是否批准，必须自足："
            "目标与验收标准；调研发现（读过哪些文件、现状如何）；步骤（每步做什么、改哪些文件）；"
            "要委派的子任务及任务书要点；风险与需要用户决定的事项。"
        )
    )


def _exit_plan_mode_tool() -> BaseTool:
    def exit_plan_mode(plan: str) -> str:
        msg = "exit_plan_mode 不会被直接执行：PermissionMiddleware 在 awrap_tool_call 里接管"
        raise RuntimeError(msg)

    async def aexit_plan_mode(plan: str) -> str:
        return exit_plan_mode(plan)

    return StructuredTool.from_function(
        name=EXIT_PLAN_MODE,
        func=exit_plan_mode,
        coroutine=aexit_plan_mode,
        description=(
            "规划模式下完成调研后调用：提交完整计划，由用户审阅、批准并选择执行方式（手动 / 自动）。"
            "计划开头写「已确认的需求」，包括用户回答过的问题。"
            "用户批准之前不会执行任何有副作用的操作；用户提了修改意见就按意见完善后再次提交。"
            "不在规划模式时不需要调用。"
        ),
        infer_schema=False,
        args_schema=_ExitPlanModeInput,
    )


class PermissionMiddleware(AgentMiddleware):
    state_schema = PermissionState

    def __init__(
        self,
        *,
        effects: Mapping[str, ToolEffect],
        default_mode: ApprovalMode,
        gate: ApprovalGate | None,
        execution_modes: tuple[ApprovalMode, ...] = ("manual", "auto"),
        irreversible: Collection[str] = (),
        judge: AutoJudge | None = None,
    ) -> None:
        super().__init__()
        self._effects = {**effects, **_KERNEL_TOOLS}
        self._irreversible = frozenset(irreversible)
        self._default_mode = default_mode
        self._gate = gate
        self._judge = judge
        self._execution_modes = execution_modes
        self.tools = [_exit_plan_mode_tool()]

    def _mode(self, state: Mapping[str, Any]) -> str:
        return str(state.get("approval_mode") or self._default_mode)

    async def awrap_model_call(
        self,
        request: ModelRequest[Any],
        handler: Callable[[ModelRequest[Any]], Awaitable[ModelResponse[Any]]],
    ) -> ModelResponse[Any]:
        if self._mode(request.state) != "plan":
            return await handler(request)
        return await handler(request.override(messages=_with_plan_reminder(request.messages)))

    async def awrap_tool_call(
        self,
        request: Any,
        handler: Callable[[Any], Awaitable[ToolMessage | Command[Any]]],
    ) -> ToolMessage | Command[Any]:
        call = request.tool_call or {}
        call_id = str(call.get("id") or "")
        name = str(call.get("name") or "")
        state = getattr(request, "state", None) or {}

        if getattr(request, "tool", None) is None:
            return await handler(request)

        wait = (state.get("waiting_on") or {}).get(call_id)
        if wait is not None:
            if wait.get("reason") != "approval":
                return await handler(request)
            outcome = (state.get("decisions") or {}).get(str(wait.get("token") or ""))
            if outcome is None:
                return Command(update={"waiting_on": {call_id: wait}})
            return release_wait(await self._settle(request, handler, outcome), call_id)

        mode = self._mode(state)
        if name == EXIT_PLAN_MODE:
            if mode != "plan":
                return _failed(call_id, name, NOT_PLANNING_RESULT)
            return await self._ask(request, handler, kind="plan", source="plan_mode",
                                   reason=t("approval.plan"))  # fmt: skip

        effect = self._effects.get(name, ToolEffect.EXTERNAL)
        verdict = MATRIX[mode][effect]
        if verdict == _ALLOW and mode == "auto" and name in self._irreversible:
            verdict = _JUDGE
        if verdict == _ALLOW:
            return await handler(request)
        if verdict == _BLOCK:
            return _failed(call_id, name, PLAN_BLOCKED_RESULT)
        label = t("action.delete") if name in self._irreversible else _EFFECT_LABEL[effect]
        if verdict == _ASK:
            reason = t("approval.manual", action=label)
            return await self._ask(
                request, handler, kind="tool", source="manual_mode", reason=reason
            )
        if self._judge is not None:
            try:
                judged = await self._judge.judge(
                    call,
                    state.get("messages") or [],
                    effects=self._effects,
                    user_tools=_USER_DECISION_TOOLS,
                )
            except Exception:
                logger.warning("判断器出错，退回请示用户：%s", name, exc_info=True)
                reason = t("approval.judgeFailed", action=label)
                return await self._ask(
                    request, handler, kind="tool", source="judge_failed", reason=reason
                )
            if judged is not None:
                if not judged.block:
                    return await handler(request)
                logger.info("判断器拦下 %s：[%s] %s", name, judged.rule, judged.reason)
                return ToolMessage(
                    content=blocked_result(judged),
                    tool_call_id=call_id,
                    name=name,
                    status="error",
                    additional_kwargs={DENIED_REASON: blocked_reason(judged)},
                )
        if effect is ToolEffect.DELEGATE:
            return await handler(request)
        reason = t("approval.autoNoJudge", action=label)
        return await self._ask(
            request, handler, kind="tool", source="auto_uncertain", reason=reason
        )

    async def _ask(
        self, request: Any, handler: Any, *, kind: str, source: str, reason: str
    ) -> ToolMessage | Command[Any]:
        from langgraph.config import get_stream_writer

        call = request.tool_call or {}
        call_id, name = str(call.get("id") or ""), str(call.get("name") or "")
        args = call.get("args") or {}
        approval_id = approval_id_for(run_id_of(request), call_id)

        if self._gate is None:
            return _failed(call_id, name, GATE_FAILED_RESULT)
        status = await self._gate.check(
            approval_id=approval_id,
            tool_name=name,
            args=args,
            kind=kind,
            source=source,
            reason=reason,
            tool_call_id=call_id,
            execution_modes=list(self._execution_modes) if kind == "plan" else None,
        )
        if status != "pending":
            return await self._settle(request, handler, {"status": status})

        event: dict[str, Any] = {
            "kind": "approval.required",
            "approval_id": approval_id,
            "tool_name": name,
            "tool_call_id": call_id,
            "args": args,
            "reason": reason,
            "approval_kind": kind,
            "source": source,
            "accepts_feedback": True,
        }
        if kind == "plan":
            event["execution_modes"] = list(self._execution_modes)
        get_stream_writer()(event)
        return Command(
            update={"waiting_on": {call_id: {"reason": "approval", "token": approval_id}}}
        )

    async def _settle(
        self, request: Any, handler: Any, outcome: Mapping[str, Any] | str
    ) -> ToolMessage | Command[Any]:
        from langgraph.config import get_stream_writer

        call = request.tool_call or {}
        call_id, name = str(call.get("id") or ""), str(call.get("name") or "")
        if isinstance(outcome, str):
            outcome = {"status": outcome}
        status = outcome.get("status")
        feedback = str(outcome.get("feedback") or "").strip()

        if status == "approved":
            if name != EXIT_PLAN_MODE:
                return await handler(request)
            new_mode = str(outcome.get("mode") or "")
            if new_mode not in self._execution_modes:
                return _failed(call_id, name, GATE_FAILED_RESULT)
            get_stream_writer()(
                {
                    "kind": "agent.mode",
                    "requested": new_mode,
                    "effective": new_mode,
                    "degraded": False,
                    "source": "plan_approved",
                }
            )
            text = f"用户已批准计划，选择以{_MODE_LABEL[new_mode]}模式执行。现在按计划开始执行。"
            message = ToolMessage(content=text, tool_call_id=call_id, name=name)
            return Command(update={"messages": [message], "approval_mode": new_mode})

        if status == "rejected":
            if name == EXIT_PLAN_MODE:
                text = (
                    f"用户没有批准这个计划，修改意见：{feedback}。按意见完善后再次调用 exit_plan_mode。"
                    if feedback
                    else "用户没有批准这个计划，也没有给出意见。请先问清楚用户希望怎么调整。"
                )
            else:
                text = (
                    f"用户拒绝执行该工具，原因：{feedback}。请据此换一种方式，或说明为什么必须使用它。"
                    if feedback
                    else REJECTED_RESULT
                )
            return _failed(call_id, name, text)
        if status == "expired":
            return _failed(call_id, name, EXPIRED_RESULT)
        return _failed(call_id, name, GATE_FAILED_RESULT)


def _with_plan_reminder(messages: list[Any]) -> list[Any]:
    index = next(
        (i for i in range(len(messages) - 1, -1, -1) if isinstance(messages[i], HumanMessage)), None
    )
    if index is None:
        return [*messages, HumanMessage(content=PLAN_REMINDER)]
    original = messages[index]
    content = original.content
    blocks = [{"type": "text", "text": content}] if isinstance(content, str) else list(content)
    reminded = original.model_copy(
        update={"content": [*blocks, {"type": "text", "text": PLAN_REMINDER}]}
    )
    return [*messages[:index], reminded, *messages[index + 1 :]]


def _failed(call_id: str, name: str, text: str) -> ToolMessage:
    return ToolMessage(content=text, tool_call_id=call_id, name=name, status="error")
