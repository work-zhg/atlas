from __future__ import annotations

from datetime import datetime
from typing import Literal, Self

from pydantic import Field, model_validator

from ._model import JsonObject, Model
from .limits import TurnLimits
from .outcomes import ErrorInfo, Outcome, SessionState, TurnState

__all__ = [
    "AckParams",
    "AcpNegotiation",
    "AgentRestart",
    "AgentUpdateParams",
    "AttachParams",
    "AttachResult",
    "BridgeInfo",
    "CloseParams",
    "CloseResult",
    "ModeState",
    "OpenParams",
    "OpenResult",
    "PermissionAnswer",
    "PermissionAskParams",
    "PermissionWithdrawParams",
    "PlatformTool",
    "ResumeSpec",
    "SeqRange",
    "SessionEndedParams",
    "SessionStateParams",
    "ToolCallParams",
    "ToolCallResult",
    "TurnCancelParams",
    "TurnCancelResult",
    "TurnRef",
    "TurnStartParams",
    "TurnStartResult",
    "TurnStateParams",
    "TurnStats",
]

Seq = Field(ge=1)
ReplayWant = Literal["none", "full"]


class ResumeSpec(Model):
    agent_session_id: str = Field(min_length=1)
    replay: ReplayWant = "none"


class PlatformTool(Model):
    name: str = Field(min_length=1, max_length=64)
    description: str
    input_schema: JsonObject


class OpenParams(Model):
    resume: ResumeSpec | None = None
    mcp_servers: list[JsonObject] = Field(default_factory=list)
    defaults: TurnLimits = Field(default_factory=TurnLimits)
    system_prompt_append: str | None = None
    platform_tools: list[PlatformTool] = Field(default_factory=list)


class AcpNegotiation(Model):
    protocol_version: int
    agent_info: JsonObject | None = None
    agent_capabilities: JsonObject = Field(default_factory=dict)


class BridgeInfo(Model):
    version: str
    instance: str


class OpenResult(Model):
    agent_session_id: str
    resumed: bool
    replayed: ReplayWant
    acp: AcpNegotiation
    bridge: BridgeInfo
    features: list[str] = Field(default_factory=list)


class AttachParams(Model):
    bridge_instance: str
    last_seq: int = Field(ge=0)


class TurnRef(Model):
    turn_id: str
    state: TurnState


class SeqRange(Model):
    first: int = Seq
    last: int = Seq

    @model_validator(mode="after")
    def _ordered(self) -> Self:
        if self.last < self.first:
            raise ValueError("last 不能小于 first")
        return self


class AttachResult(Model):
    state: SessionState
    turn: TurnRef | None = None
    resend_from: int = Seq
    gaps: list[SeqRange] = Field(default_factory=list)


class AckParams(Model):
    seq: int = Field(ge=0)


class CloseParams(Model):
    pass


class CloseResult(Model):
    pass


class ModeState(Model):
    requested: str | None = None
    effective: str | None = None
    available: list[str] = Field(default_factory=list)
    degraded: bool = False


class AgentRestart(Model):
    restarts: int = Field(ge=0)
    cause: str | None = None
    resumed: bool | None = None
    agent_session_id: str | None = None
    mode: ModeState | None = None


class SessionStateParams(Model):
    seq: int = Seq
    state: Literal["recovering", "ready"]
    agent: AgentRestart


class SessionEndedParams(Model):
    seq: int = Seq
    cause: str
    error: ErrorInfo | None = None


class TurnStartParams(Model):
    turn_id: str = Field(min_length=1)
    prompt: list[JsonObject] = Field(min_length=1)
    limits: TurnLimits | None = None
    trace: str | None = None
    mode: str | None = None


class TurnStartResult(Model):
    accepted: bool = True


class TurnCancelParams(Model):
    turn_id: str


class TurnCancelResult(Model):
    state: Literal["cancelling", "ended"]


class TurnStats(Model):
    elapsed_s: float = Field(ge=0)
    awaiting_permission_s: float = Field(ge=0)


class TurnStateParams(Model):
    seq: int = Seq
    turn_id: str
    state: TurnState
    outcome: Outcome | None = None
    stats: TurnStats | None = None
    mode: ModeState | None = None

    @model_validator(mode="after")
    def _outcome_iff_ended(self) -> Self:
        if (self.state == TurnState.ENDED) != (self.outcome is not None):
            raise ValueError("outcome 必须且只能在 state = ended 时出现")
        return self


class PermissionAskParams(Model):
    seq: int = Seq
    turn_id: str
    request: JsonObject
    expires_at: datetime | None = None
    expires_in_s: float | None = Field(default=None, ge=0)


class PermissionAnswer(Model):
    option_id: str | None = None
    reject: bool | None = None

    @model_validator(mode="after")
    def _exactly_one(self) -> Self:
        if (self.option_id is None) == (self.reject is not True):
            raise ValueError("optionId 与 reject: true 必须恰好给出其一")
        return self


class PermissionWithdrawParams(Model):
    seq: int = Seq
    ask_id: int
    reason: Literal["turn_ended", "expired", "agent_withdrew"]


class ToolCallParams(Model):
    seq: int = Seq
    turn_id: str
    name: str
    arguments: JsonObject = Field(default_factory=dict)
    call_id: str


class ToolCallResult(Model):
    content: str
    is_error: bool = False


class AgentUpdateParams(Model):
    seq: int = Seq
    origin: Literal["replay", "turn", "stray"]
    turn_id: str | None = None
    update: JsonObject

    @model_validator(mode="after")
    def _turn_id_iff_turn(self) -> Self:
        if (self.origin == "turn") != (self.turn_id is not None):
            raise ValueError("turnId 必须且只能在 origin = turn 时出现")
        return self
