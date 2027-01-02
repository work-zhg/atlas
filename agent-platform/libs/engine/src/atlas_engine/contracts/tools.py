from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable, Iterator, Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

from pydantic import BaseModel

from .calls import FileVersion, Outcome, ToolContent
from .ledger import ToolDefinition
from .permission import ToolEffect

__all__ = [
    "CallContext",
    "NotSent",
    "OnBreak",
    "ToolContent",
    "ToolResult",
    "ToolSpec",
    "current_call",
    "running_call",
    "schema_of",
]


class OnBreak(StrEnum):
    RERUN = "rerun"
    ATTACH = "attach"
    COMPARE = "compare"
    UNKNOWN = "unknown"


class NotSent(Exception):
    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


@dataclass(frozen=True)
class ToolResult:
    content: ToolContent
    artifact: Any = None
    outcome: Outcome = Outcome.DONE
    file: FileVersion | None = None
    state: Mapping[str, Any] = field(default_factory=dict)

    @property
    def is_error(self) -> bool:
        return self.outcome is not Outcome.DONE

    @classmethod
    def failed(cls, content: ToolContent, artifact: Any = None) -> ToolResult:
        return cls(content, artifact, Outcome.FAILED)


type Recover = Callable[[dict[str, Any], Mapping[str, Any] | None], Awaitable[ToolResult | None]]


@dataclass(frozen=True)
class CallContext:
    call_id: str
    begin: Callable[[Mapping[str, Any]], Awaitable[None]]
    seen: Callable[[str], str | None] = lambda _path: None
    stop: asyncio.Event = field(default_factory=asyncio.Event)
    state: Mapping[str, Any] = field(default_factory=dict)


_CALL: ContextVar[CallContext | None] = ContextVar("atlas_call", default=None)


def current_call() -> CallContext | None:
    return _CALL.get()


@contextmanager
def running_call(context: CallContext) -> Iterator[None]:
    token = _CALL.set(context)
    try:
        yield
    finally:
        _CALL.reset(token)


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    parameters: type[BaseModel] | dict[str, Any]
    call: Callable[..., Awaitable[ToolResult | str]]
    effect: ToolEffect
    on_break: OnBreak
    timeout_s: float | None
    server: str = ""
    recover: Recover | None = None
    definition: ToolDefinition = field(init=False, compare=False)

    def __post_init__(self) -> None:
        if self.marks_itself and self.recover is None:
            raise ValueError(f"{self.name}：断了要接上或者对指纹的工具，必须说明怎么接")
        object.__setattr__(
            self,
            "definition",
            ToolDefinition(self.name, self.description, schema_of(self.parameters)),
        )

    @property
    def changes(self) -> bool:
        return self.effect not in (ToolEffect.READ, ToolEffect.PLAN)

    @property
    def marks_itself(self) -> bool:
        return self.on_break in (OnBreak.ATTACH, OnBreak.COMPARE)


def schema_of(parameters: type[BaseModel] | Mapping[str, Any]) -> dict[str, Any]:
    if isinstance(parameters, type) and issubclass(parameters, BaseModel):
        schema = parameters.model_json_schema()
    else:
        schema = dict(parameters)
    schema.pop("title", None)
    schema.setdefault("type", "object")
    schema.setdefault("properties", {})
    return schema
