from __future__ import annotations

import logging
from collections.abc import Collection, Mapping
from typing import Any, Literal

from pydantic import BaseModel, Field

from atlas_engine.contracts import ApprovalGate, ApprovalMode, ToolEffect
from atlas_engine.contracts.approval import approval_id_for
from atlas_engine.contracts.calls import CallResult, ToolCall
from atlas_engine.contracts.events import EventType
from atlas_engine.contracts.tool_names import ASK_USER_QUESTION
from atlas_engine.contracts.tools import OnBreak, ToolSpec
from atlas_engine.i18n import t
from atlas_engine.kernel.emit import emit
from atlas_engine.kernel.gates.base import PASS, Gate, Held, Refused, Ruling, ask_event, refuse
from atlas_engine.kernel.gates.judge import AutoJudge, blocked_reason, blocked_result
from atlas_engine.kernel.gates.people import handled_by_gate
from atlas_engine.kernel.toolbox import Toolbox
from atlas_engine.kernel.turn import Turn

__all__ = [
    "EXIT_PLAN_MODE",
    "EXPIRED_RESULT",
    "GATE_FAILED_RESULT",
    "MATRIX",
    "NOT_PLANNING_RESULT",
    "PLAN_BLOCKED_RESULT",
    "REJECTED_RESULT",
    "PermissionGate",
    "exit_plan_mode_tool",
]

logger = logging.getLogger(__name__)

EXIT_PLAN_MODE = "exit_plan_mode"

PLAN_BLOCKED_RESULT = (
    "当前是规划模式，不能写文件、执行命令或委派 —— 这个调用没有执行。"
    "请先用 exit_plan_mode 提交计划，用户批准后再执行。"
)
NOT_PLANNING_RESULT = "当前不在规划模式，不需要提交计划，直接执行即可。"
REJECTED_RESULT = "用户拒绝执行该工具。请换一种方式完成任务，或说明为什么必须使用它。"
EXPIRED_RESULT = "这次审批已经作废，该工具未被执行。"
GATE_FAILED_RESULT = (
    "审批系统故障，该工具未被执行 —— 这不是用户的拒绝，没有人看到过这次请求。"
    "请把这个故障如实报告给用户，不要改用别的方式绕过它。"
)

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

_USER_DECISION_TOOLS = frozenset({EXIT_PLAN_MODE, ASK_USER_QUESTION})

_EFFECT_LABEL = {
    ToolEffect.WRITE: t("action.write"),
    ToolEffect.EXECUTE: t("action.execute"),
    ToolEffect.EXTERNAL: t("action.external"),
    ToolEffect.DELEGATE: t("action.delegate"),
}
_MODE_LABEL = {"plan": "规划", "manual": "手动", "auto": "自动"}


class _ExitPlanModeInput(BaseModel):
    plan: str = Field(
        description=(
            "完整的计划（Markdown）。用户只看这一段来决定是否批准，必须自足："
            "目标与验收标准；调研发现（读过哪些文件、现状如何）；步骤（每步做什么、改哪些文件）；"
            "要委派的子任务及任务书要点；风险与需要用户决定的事项。"
        )
    )


def exit_plan_mode_tool() -> ToolSpec:
    return ToolSpec(
        name=EXIT_PLAN_MODE,
        description=(
            "规划模式下完成调研后调用：提交完整计划，由用户审阅、批准并选择执行方式（手动 "
            "/ 自动）。"
            "计划开头写「已确认的需求」，包括用户回答过的问题。"
            "用户批准之前不会执行任何有副作用的操作；用户提了修改意见就按意见完善后再次提交。"
            "不在规划模式时不需要调用。"
        ),
        parameters=_ExitPlanModeInput,
        call=handled_by_gate,
        effect=ToolEffect.PLAN,
        on_break=OnBreak.RERUN,
        timeout_s=None,
    )


class PermissionGate(Gate):
    def __init__(
        self,
        toolbox: Toolbox,
        *,
        default_mode: ApprovalMode,
        gate: ApprovalGate | None,
        execution_modes: tuple[ApprovalMode, ...] = ("manual", "auto"),
        irreversible: Collection[str] = (),
        judge: AutoJudge | None = None,
    ) -> None:
        self._toolbox = toolbox
        self._default_mode = default_mode
        self._gate = gate
        self._execution_modes = execution_modes
        self._irreversible = frozenset(irreversible)
        self._judge = judge

    def mode(self, turn: Turn) -> str:
        return str(turn.state.get("approval_mode") or self._default_mode)

    async def admit(self, turn: Turn, call: ToolCall) -> Ruling:
        if (wait := turn.waits.get(call.id)) is not None:
            if wait.get("reason") != "approval":
                return PASS
            outcome = turn.decisions.get(str(wait.get("token") or ""))
            return Held(wait) if outcome is None else self._settle(call, outcome)
        mode = self.mode(turn)
        if call.name == EXIT_PLAN_MODE:
            if mode != "plan":
                return refuse(call, NOT_PLANNING_RESULT)
            return await self._ask(turn, call, "plan", "plan_mode", t("approval.plan"))
        tool = self._toolbox.find(call.name)
        effect = tool.effect if tool is not None else ToolEffect.EXTERNAL
        verdict = MATRIX[mode][effect]
        final = call.name in self._irreversible
        if verdict == _ALLOW and mode == "auto" and final:
            verdict = _JUDGE
        if verdict == _ALLOW:
            return PASS
        if verdict == _BLOCK:
            return refuse(call, PLAN_BLOCKED_RESULT)
        label: str = t("action.delete") if final else _EFFECT_LABEL[effect]
        if verdict == _ASK:
            reason = t("approval.manual", action=label)
            return await self._ask(turn, call, "tool", "manual_mode", reason)
        return await self._judged(turn, call, effect, label)

    async def _judged(self, turn: Turn, call: ToolCall, effect: ToolEffect, label: str) -> Ruling:
        if self._judge is not None:
            try:
                judged = await self._judge.judge(
                    call,
                    turn.entries,
                    effects=self._toolbox.effects(),
                    user_tools=_USER_DECISION_TOOLS,
                    said=[entry.text for entry in turn.taken],
                )
            except Exception:
                logger.warning("判断器出错，退回请示用户：%s", call.name, exc_info=True)
                reason = t("approval.judgeFailed", action=label)
                return await self._ask(turn, call, "tool", "judge_failed", reason)
            if judged is not None:
                if not judged.block:
                    return PASS
                logger.info("判断器拦下 %s：[%s]", call.name, judged.rule)
                denied = blocked_reason(judged)
                return refuse(call, blocked_result(judged), denied_reason=denied)
        if effect is ToolEffect.DELEGATE:
            return PASS
        reason = t("approval.autoNoJudge", action=label)
        return await self._ask(turn, call, "tool", "auto_uncertain", reason)

    async def _ask(self, turn: Turn, call: ToolCall, kind: str, source: str, reason: str) -> Ruling:
        if self._gate is None:
            return refuse(call, GATE_FAILED_RESULT)
        approval_id = approval_id_for(turn.run_id, call.id)
        modes = list(self._execution_modes) if kind == "plan" else None
        status = await self._gate.check(
            approval_id=approval_id,
            tool_name=call.name,
            args=call.args,
            kind=kind,
            source=source,
            reason=reason,
            tool_call_id=call.id,
            execution_modes=modes,
        )
        if status != "pending":
            return self._settle(call, {"status": status})
        shown = ask_event(
            call,
            approval_id=approval_id,
            args=call.args,
            kind=kind,
            source=source,
            reason=reason,
            execution_modes=modes,
            ordered=self._toolbox.changes(call.name),
        )
        return Held({"reason": "approval", "token": approval_id}, ask=shown)

    def _settle(self, call: ToolCall, outcome: Mapping[str, Any] | str) -> Ruling:
        given = {"status": outcome} if isinstance(outcome, str) else outcome
        status = given.get("status")
        if status == "approved":
            if call.name != EXIT_PLAN_MODE:
                return PASS
            return self._planned(call, str(given.get("mode") or ""))
        if status == "rejected":
            return refuse(call, _rejected(call.name, str(given.get("feedback") or "").strip()))
        return refuse(call, EXPIRED_RESULT if status == "expired" else GATE_FAILED_RESULT)

    def _planned(self, call: ToolCall, mode: str) -> Ruling:
        if mode not in self._execution_modes:
            return refuse(call, GATE_FAILED_RESULT)
        emit(
            EventType.AGENT_MODE,
            {"requested": mode, "effective": mode, "degraded": False, "source": "plan_approved"},
        )
        text = f"用户已批准计划，选择以{_MODE_LABEL[mode]}模式执行。现在按计划开始执行。"
        return Refused(CallResult(call.id, call.name, text), state={"approval_mode": mode})


def _rejected(name: str, feedback: str) -> str:
    if name == EXIT_PLAN_MODE:
        return (
            f"用户没有批准这个计划，修改意见：{feedback}。按意见完善后再次调用 exit_plan_mode。"
            if feedback
            else "用户没有批准这个计划，也没有给出意见。请先问清楚用户希望怎么调整。"
        )
    return (
        f"用户拒绝执行该工具，原因：{feedback}。请据此换一种方式，或说明为什么必须使用它。"
        if feedback
        else REJECTED_RESULT
    )
