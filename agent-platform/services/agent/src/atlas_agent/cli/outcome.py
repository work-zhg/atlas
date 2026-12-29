from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from atlas_engine.contracts.events import EventType
from atlas_host import HostErrorCode
from atlas_jsonrpc import RpcFault

from ..i18n import t
from .translate.acp_v1 import CliUpdateTranslator, EventIntent, StopMapping

__all__ = ["TurnAbort", "TurnOutcome", "failed", "fault_intent"]

_ZERO_USAGE = {
    "input_tokens": 0,
    "output_tokens": 0,
    "total_tokens": 0,
    "cache_read": 0,
    "cache_creation": 0,
    "thinking_tokens": 0,
}


class TurnAbort(Exception):
    def __init__(self, intent: EventIntent) -> None:
        super().__init__(intent[1].get("message", ""))
        self.intent = intent


def failed(kind: str, message: str) -> EventIntent:
    return EventType.RUN_FAILED, {"error_kind": kind, "message": message, "retryable": True}


def fault_intent(fault: RpcFault) -> EventIntent:
    data = fault.data if isinstance(fault.data, dict) else {}
    cause = str(data.get("cause", ""))
    if fault.code == HostErrorCode.AGENT_UNAVAILABLE:
        return failed("runtime_crashed", t("cli.startFailed", cause=cause, message=fault.message))
    if fault.code == HostErrorCode.OPEN_TIMEOUT:
        return failed("runtime_unreachable", t("cli.openTimeout", message=fault.message))
    if fault.code == HostErrorCode.AGENT_ERROR:
        return failed("agent_error", t("cli.error", message=fault.message))
    return failed("runtime_unreachable", t("cli.bridgeRefused", fault_code=fault.code, cause=cause))


@dataclass(frozen=True)
class TurnOutcome:
    kind: str
    cause: str | None = None
    stop_reason: str = ""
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
        sealed = translator.finish_thinking()
        if self.kind == "completed":
            return [*sealed, *self._completed(translator)]
        if self.kind == "cancelled":
            return [*sealed, *self._cancelled(translator, timeout)]
        return [*sealed, *self._failed(translator)]

    def _usage(self) -> dict[str, Any] | None:
        usage: dict[str, Any] | None = StopMapping.usage(self.response)
        if usage is not None and (model := StopMapping.model(self.response)):
            usage = {**usage, "model": model}
        return usage

    def _completed(self, translator: CliUpdateTranslator) -> list[EventIntent]:
        answer = translator.answer
        usage = self._usage() or dict(_ZERO_USAGE)
        said: EventIntent = (EventType.MESSAGE_COMPLETED, {"content": answer.content()})
        if answer.silenced:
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
            return [*out, failed("run_timeout", t("cli.turnTooLong", timeout=f"{timeout:.0f}"))]
        if self.cause == "idle":
            return [*out, failed("agent_stalled", t("cli.stalled"))]
        return [*out, failed("runtime_interrupted", t("cli.interrupted", cause=self.cause))]

    def _failed(self, translator: CliUpdateTranslator) -> list[EventIntent]:
        if self.cause == "agent_error":
            acp = self.error.get("acp") or {}
            message = acp.get("message") or self.error.get("detail") or t("cli.agentError")
            return [failed("agent_error", t("cli.error", message=message))]
        if self.cause == "cancel_unanswered":
            return translator.crash(t("cli.cancelUnanswered"))
        if self.cause == "mode_unavailable":
            detail = self.error.get("detail")
            message = (
                t("cli.modeUnavailableWhy", detail=detail) if detail else t("cli.modeUnavailable")
            )
            return [failed("mode_unavailable", message)]
        if self.cause == "session_ended":
            return translator.crash(t("cli.sessionEnded", detail=self.detail))
        return translator.crash()
