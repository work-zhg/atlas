from __future__ import annotations

import re
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

__all__ = [
    "Action",
    "AgentExperimentConfig",
    "Budget",
    "Expectation",
    "RunExpect",
    "SimulatedUser",
    "Task",
    "TrialResult",
    "Trigger",
    "Turn",
    "VariantConfig",
    "Verifier",
]


class Budget(BaseModel):
    wall_s: float = 900.0
    max_tokens: int = 2_000_000


class Verifier(BaseModel):
    mode: Literal["container", "sandbox"] = "container"
    command: str = "python /verifier/verify.py"
    image: str = "python:3.12-slim"
    timeout_s: float = 120.0
    dest: str = "/tests"
    cwd: str = "/app"
    reward_file: str = "/logs/verifier/reward.txt"


_POLICY = re.compile(r"^(approve_all|deny_all|deny_first|delay:\d+)$")


def _check_policy(v: str | None) -> str | None:
    if v is not None and not _POLICY.match(v):
        raise ValueError(f"审批策略 {v!r} 不认识：approve_all | deny_all | deny_first | delay:<秒>")
    return v


class Expectation(BaseModel):
    desc: str = ""
    gate: bool = True
    event: str | None = None
    metric: str | None = None
    where: dict[str, Any] = Field(default_factory=dict)
    count: str = ">=1"

    @field_validator("count")
    @classmethod
    def _count(cls, v: str) -> str:
        if not re.match(r"^(>=|<=|==|>|<)\d+$", v.replace(" ", "")):
            raise ValueError(f"count 写成 >=n / <=n / ==n / >n / <n，而不是 {v!r}")
        return v.replace(" ", "")

    def key(self) -> str:
        return f"event:{self.event}" if self.event else f"metric:{self.metric}"


class RunExpect(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["succeeded", "failed", "cancelled", "interrupted"] = "succeeded"
    error_kind: list[str] = Field(default_factory=list)
    message: str | None = None

    def matches(self, status: str, error_kind: str | None, message: str | None) -> bool:
        if status != self.status:
            return False
        if self.error_kind and (error_kind or "") not in self.error_kind:
            return False
        return self.message is None or self.message in (message or "")


class SimulatedUser(BaseModel):
    brief: str


class Turn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str
    wait_s: float = 0.0


ActionKind = Literal[
    "cancel_run",
    "kill_server",
    "restart_server",
    "pause_server",
    "resume_server",
    "delete_sandbox",
    "block_sandbox",
    "unblock_sandbox",
    "scale_lifecycle",
    "kill_cli",
]


class Trigger(BaseModel):
    model_config = ConfigDict(extra="forbid")

    event: str
    tool: str | None = None
    mark: str | None = None
    nth: int = 1


class Action(BaseModel):
    model_config = ConfigDict(extra="forbid")

    do: ActionKind
    when: Trigger | None = None
    after_s: float = 0.0
    deadline_s: float | None = None
    args: dict[str, Any] = Field(default_factory=dict)
    desc: str = ""


class Task(BaseModel):
    id: str
    suite: str
    category: Literal["cli", "code", "data", "tool", "dialog", "security", "eng"] = "cli"
    tags: list[str] = Field(default_factory=list)
    instruction: str
    locale: str = "zh-CN"
    files: dict[str, str | bytes] = Field(default_factory=dict)
    verifier: Verifier = Field(default_factory=Verifier)
    budget: Budget = Field(default_factory=Budget)
    dir: str = ""
    expect: list[Expectation] = Field(default_factory=list)
    approval_policy: str | None = None
    agent_patch: dict[str, Any] = Field(default_factory=dict)
    setup: list[str] = Field(default_factory=list)
    thread_memory: Literal["on", "off"] = "off"
    wait_memory_s: float = 0.0
    serial: bool = False
    sse_disconnect_after: int | None = None
    user: SimulatedUser | None = None
    turns: list[Turn] = Field(default_factory=list)
    actions: list[Action] = Field(default_factory=list)
    reclaim_within_s: float | None = None
    reclaim_scope: Literal["thread", "subagents", "image"] = "thread"
    run_outcomes: dict[int, RunExpect] = Field(default_factory=dict)
    title_within_s: float | None = None
    known_defect: str | None = None
    sandbox_errors_expected: bool = False

    @field_validator("approval_policy")
    @classmethod
    def _policy(cls, v: str | None) -> str | None:
        return _check_policy(v)

    def injects_faults(self) -> bool:
        return self.sandbox_errors_expected or any(a.do != "cancel_run" for a in self.actions)

    def needs_cluster(self) -> bool:
        return self.injects_faults() or self.reclaim_within_s is not None


class VariantConfig(BaseModel):
    adapter: Literal["atlas"] = "atlas"
    agent: dict[str, Any]
    description: str = ""


class AgentExperimentConfig(BaseModel):
    name: str
    kind: Literal["agent"] = "agent"
    suites: list[str]
    tags_any: list[str] = Field(default_factory=list)
    tags_none: list[str] = Field(default_factory=list)
    limit: int | None = None
    api_retry_s: float = 60.0
    trials: int = 3
    concurrency: int = 3
    approval_policy: str = "approve_all"
    user_model: str | None = None
    variants: dict[str, VariantConfig]
    comparisons: list[tuple[str, str]] = Field(default_factory=list)
    delete_threads: bool = True

    @field_validator("approval_policy")
    @classmethod
    def _policy(cls, v: str | None) -> str | None:
        return _check_policy(v)


class TrialResult(BaseModel):
    task_id: str
    variant: str
    trial: int
    outcome: str
    passed: bool = False
    score: float = 0.0
    verifier_output: str = ""
    error: str | None = None
    metrics: dict[str, Any] = Field(default_factory=dict)
    final_message: str = ""
    wall_s: float = 0.0
    refs: dict[str, Any] = Field(default_factory=dict)
    expectations: list[dict[str, Any]] = Field(default_factory=list)
    expect_ok: bool | None = None
    retried: bool = False
    known_defect: str | None = None
    actions: list[dict[str, Any]] = Field(default_factory=list)
