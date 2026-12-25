from __future__ import annotations

from enum import StrEnum
from typing import Literal, NotRequired, TypedDict

from .approval import ApprovalState

__all__ = [
    "APPROVAL_MODES",
    "AnswerSource",
    "ApprovalKind",
    "ApprovalMode",
    "ApprovalOutcome",
    "QuestionAnswer",
    "TakeoverLogin",
    "ToolEffect",
]

ApprovalMode = Literal["plan", "manual", "auto"]

APPROVAL_MODES: tuple[ApprovalMode, ...] = ("plan", "manual", "auto")


class ToolEffect(StrEnum):
    READ = "read"
    PLAN = "plan"
    WRITE = "write"
    EXECUTE = "execute"
    EXTERNAL = "external"
    DELEGATE = "delegate"


AnswerSource = Literal["user", "recommended", "skipped"]


class QuestionAnswer(TypedDict):
    selected: list[str]
    other: str | None
    by: AnswerSource


class TakeoverLogin(TypedDict):
    saved: bool
    sites: list[str]


class ApprovalOutcome(TypedDict):
    status: ApprovalState
    mode: NotRequired[ApprovalMode]
    feedback: NotRequired[str]
    answers: NotRequired[list[QuestionAnswer]]
    login: NotRequired[TakeoverLogin]


ApprovalKind = Literal["tool", "plan", "question", "takeover"]
