from __future__ import annotations

import asyncio
from collections.abc import Mapping
from typing import Any

from atlas_base import Text, said
from opentelemetry import propagate

from .problems import AuthHint, ConnectProblem

__all__ = [
    "AuthHint",
    "ConnectProblem",
    "DiscoveryFailed",
    "InvalidArguments",
    "NotConnected",
    "UpstreamError",
    "UpstreamFailure",
    "UpstreamUnavailable",
    "describe_error",
    "root_causes",
    "tool_result",
    "trace_headers",
]


class UpstreamFailure(Exception):
    pass


class NotConnected(UpstreamFailure):
    def __init__(
        self,
        message: str,
        problem: ConnectProblem = ConnectProblem.UNREACHABLE,
        auth: AuthHint | None = None,
    ) -> None:
        super().__init__(message)
        self.problem, self.auth = problem, auth


class UpstreamUnavailable(NotConnected):
    def __init__(
        self,
        message: str,
        problem: ConnectProblem = ConnectProblem.UNREACHABLE,
        auth: AuthHint | None = None,
        *,
        sent: bool = False,
    ) -> None:
        super().__init__(message, problem, auth)
        self.sent = sent


class UpstreamError(UpstreamFailure):
    def __init__(self, code: int, message: str, data: Any = None) -> None:
        super().__init__(message)
        self.code, self.message, self.data = code, message, data


class DiscoveryFailed(NotConnected):
    @classmethod
    def of(cls, cause: NotConnected, message: str | None = None) -> DiscoveryFailed:
        return cls(message or said(cause), cause.problem, cause.auth)


class InvalidArguments(UpstreamFailure):
    pass


def trace_headers() -> dict[str, str]:
    carrier: dict[str, str] = {}
    propagate.inject(carrier)
    return carrier


def tool_result(
    text: str, *, structured: Mapping[str, Any] | None = None, is_error: bool = False
) -> dict[str, Any]:
    out: dict[str, Any] = {"content": [{"type": "text", "text": text}], "isError": is_error}
    if structured is not None:
        out["structuredContent"] = dict(structured)
    return out


def root_causes(exc: BaseException) -> list[BaseException]:
    if isinstance(exc, BaseExceptionGroup):
        return [root for sub in exc.exceptions for root in root_causes(sub)]
    cause = exc.__cause__
    if cause is not None and not isinstance(cause, asyncio.CancelledError):
        return root_causes(cause)
    return [exc]


def describe_error(exc: BaseException) -> str:
    root = root_causes(exc)[0]
    words = said(root)
    if isinstance(words, Text):
        return words
    text = words or type(root).__name__
    return f"{type(root).__name__}: {text}"[:500]
