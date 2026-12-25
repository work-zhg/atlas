from __future__ import annotations

from enum import StrEnum
from typing import Annotated, Literal

from pydantic import Field

from ._model import JsonObject, Model

__all__ = [
    "CancelCause",
    "Cancelled",
    "Completed",
    "ErrorInfo",
    "FailCause",
    "Failed",
    "Outcome",
    "SessionState",
    "TurnState",
]


class TurnState(StrEnum):
    RUNNING = "running"
    AWAITING_PERMISSION = "awaiting_permission"
    CANCELLING = "cancelling"
    ENDED = "ended"


class SessionState(StrEnum):
    READY = "ready"
    IN_TURN = "in_turn"
    RECOVERING = "recovering"
    ENDED = "ended"


class CancelCause(StrEnum):
    REQUESTED = "requested"
    DEADLINE = "deadline"
    IDLE = "idle"
    UPSTREAM_LOST = "upstream_lost"
    SESSION_CLOSING = "session_closing"
    POD_TERMINATING = "pod_terminating"


class FailCause(StrEnum):
    AGENT_ERROR = "agent_error"
    AGENT_EXITED = "agent_exited"
    CANCEL_UNANSWERED = "cancel_unanswered"
    MODE_UNAVAILABLE = "mode_unavailable"


class ErrorInfo(Model):
    cause: str
    detail: str | None = None
    acp: JsonObject | None = None


class Completed(Model):
    kind: Literal["completed"] = "completed"
    stop_reason: str
    response: JsonObject | None = None


class Cancelled(Model):
    kind: Literal["cancelled"] = "cancelled"
    cause: CancelCause
    response: JsonObject | None = None


class Failed(Model):
    kind: Literal["failed"] = "failed"
    cause: FailCause
    error: ErrorInfo | None = None


Outcome = Annotated[Completed | Cancelled | Failed, Field(discriminator="kind")]
