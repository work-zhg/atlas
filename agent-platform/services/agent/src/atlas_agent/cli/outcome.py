"""一轮的结果 → 终止事件（c4-model/agent/cli-runtime/code-cli-runtime-turn.html · TurnOutcome）。

bridge 回报的一轮结果：完成、取消（用户要求、静默到点、Pod 终止…）、失败（CLI 报错、进程退出、
取消后没回应…）。完成时交给内容翻译按 CLI 的结束原因出终止事件；取消和失败在这里按原因出。
工具被拦下而 CLI 一个字没说时，给出列着被拦工具名字的错误，而不是一轮空白。
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from atlas_engine.contracts.events import EventType
from atlas_host import HostErrorCode
from atlas_jsonrpc import RpcFault

from .translate.acp_v1 import CliUpdateTranslator, EventIntent, StopMapping

__all__ = ["TurnAbort", "TurnOutcome", "failed", "fault_intent"]

#: 没有上报用量时的 usage.updated（token 照样要记账，只是记为 0）
_ZERO_USAGE = {
    "input_tokens": 0,
    "output_tokens": 0,
    "total_tokens": 0,
    "cache_read": 0,
    "cache_creation": 0,
    "thinking_tokens": 0,
}


class TurnAbort(Exception):
    """一轮没法开始或接着跑：带着要产出的那条 run.failed。"""

    def __init__(self, intent: EventIntent) -> None:
        super().__init__(intent[1].get("message", ""))
        self.intent = intent


def failed(kind: str, message: str) -> EventIntent:
    return EventType.RUN_FAILED, {"error_kind": kind, "message": message, "retryable": True}


def fault_intent(fault: RpcFault) -> EventIntent:
    """bridge 拒绝了请求 → run.failed。"""
    data = fault.data if isinstance(fault.data, dict) else {}
    cause = str(data.get("cause", ""))
    if fault.code == HostErrorCode.AGENT_UNAVAILABLE:
        return failed("runtime_crashed", f"CLI 起不来（{cause}）：{fault.message}")
    if fault.code == HostErrorCode.OPEN_TIMEOUT:
        return failed("runtime_unreachable", f"打开 CLI 会话超时：{fault.message}")
    if fault.code == HostErrorCode.AGENT_ERROR:
        return failed("agent_error", f"CLI 报错：{fault.message}")
    return failed("runtime_unreachable", f"bridge 拒绝了请求（{fault.code} {cause}）")


@dataclass(frozen=True)
class TurnOutcome:
    """bridge 回报的一轮结果（turn.state(ended) 的 outcome）：完成、取消（cause）、失败（cause、
    error）。
    """

    kind: str
    cause: str | None = None
    stop_reason: str = ""
    #: CLI 的 prompt 响应原文：里面有用量和实际用的模型
    response: Any = None
    error: Mapping[str, Any] = field(default_factory=dict)
    detail: str = ""

    @classmethod
    def of(cls, wire: Mapping[str, Any]) -> TurnOutcome:
        return cls(
            kind=str(wire.get("kind") or ""),
            cause=wire.get("cause"),
            stop_reason=str(wire.get("stopReason")),
            response=wire.get("response"),
            error=wire.get("error") or {},
            detail=str(wire.get("detail")),
        )

    @classmethod
    def user_cancelled(cls) -> TurnOutcome:
        return cls("cancelled", cause="requested")

    @classmethod
    def session_ended(cls, cause: str) -> TurnOutcome:
        return cls("failed", cause="session_ended", detail=cause)

    def terminal_events(self, translator: CliUpdateTranslator, timeout: float) -> list[EventIntent]:
        """→ 终止事件意图。还没封口的思考先封口（前端据此停表）。"""
        sealed = translator.finish_thinking()
        if self.kind == "completed":
            return [*sealed, *self._completed(translator)]
        if self.kind == "cancelled":
            return [*sealed, *self._cancelled(translator, timeout)]
        return [*sealed, *self._failed(translator)]

    def _usage(self) -> dict[str, Any] | None:
        usage: dict[str, Any] | None = StopMapping.usage(self.response)
        if usage is not None and (model := StopMapping.model(self.response)):
            # 遥测据此给这一轮的总用量计价（RunTrace 的 ACP 合成 Generation）；执行器只取整数字段
            usage = {**usage, "model": model}
        return usage

    def _completed(self, translator: CliUpdateTranslator) -> list[EventIntent]:
        answer = translator.answer
        usage = self._usage() or dict(_ZERO_USAGE)
        said: EventIntent = (EventType.MESSAGE_COMPLETED, {"content": answer.content()})
        if answer.silenced:
            # 「工具被挡下且一个字没说」报成成功的话，父智能体拿到一句含糊的「没有产出」，会去排查
            # 一个不存在的问题
            return [
                said,
                (EventType.USAGE_UPDATED, usage),
                failed("subagent_silent", answer.silent_message()),
            ]
        return [said, *translator.stop(self.stop_reason, usage)]

    def _cancelled(self, translator: CliUpdateTranslator, timeout: float) -> list[EventIntent]:
        usage = self._usage()
        out: list[EventIntent] = [
            (EventType.MESSAGE_COMPLETED, {"content": translator.answer.content()})
        ]
        if self.cause == "requested":
            return [*out, *translator.stop("cancelled", usage)]
        if usage is not None:
            out.append((EventType.USAGE_UPDATED, dict(usage)))
        if self.cause == "deadline":
            return [*out, failed("run_timeout", f"acp 一轮超过 {timeout:.0f}s，已取消")]
        if self.cause == "idle":
            return [*out, failed("agent_stalled", "agent 长时间没有任何进展，已取消这一轮")]
        return [*out, failed("runtime_interrupted", f"这一轮被中断（{self.cause}）")]

    def _failed(self, translator: CliUpdateTranslator) -> list[EventIntent]:
        if self.cause == "agent_error":
            acp = self.error.get("acp") or {}
            message = str(acp.get("message") or self.error.get("detail") or "agent 返回了错误")
            return [failed("agent_error", f"CLI 报错：{message}")]
        if self.cause == "cancel_unanswered":
            return translator.crash("取消后 CLI 没有响应，已被终止并重启")
        if self.cause == "mode_unavailable":
            detail = str(self.error.get("detail") or "")
            message = f"CLI 无法切换到要求的权限模式，这一轮没有执行。{detail}"
            return [failed("mode_unavailable", message)]
        if self.cause == "session_ended":
            return translator.crash(f"会话已被 bridge 结束（{self.detail}）")
        return translator.crash()
