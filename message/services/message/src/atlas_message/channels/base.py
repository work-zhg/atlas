from __future__ import annotations

from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from typing import Any, Literal, Protocol

from .spec import ChannelSpec

__all__ = [
    "ChannelAdapter",
    "ChannelUnavailable",
    "ChatKind",
    "Credential",
    "CredentialRejected",
    "InboundContent",
    "LookupRefused",
    "RawMessage",
    "SendOutcome",
    "SendResult",
    "Target",
]

type ChatKind = Literal["single", "group"]
type Credential = Mapping[str, str]


class CredentialRejected(Exception):
    pass


class ChannelUnavailable(Exception):
    pass


class LookupRefused(Exception):
    pass


@dataclass(frozen=True)
class RawMessage:
    message_id: str
    conversation: str
    sent_at: datetime
    body: dict[str, Any]


@dataclass(frozen=True)
class InboundContent:
    chat_kind: ChatKind
    sender: str | None
    sender_name: str
    sender_org: str
    text: str
    chat_title: str | None = None
    skipped: tuple[str, ...] = ()


@dataclass(frozen=True)
class Target:
    kind: ChatKind
    conversation: str
    peer: str | None


class SendOutcome(StrEnum):
    SENT = "sent"
    RETRY = "retry"
    REJECTED = "rejected"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class SendResult:
    outcome: SendOutcome
    external_id: str | None = None
    reason: str | None = None
    credential_bad: bool = field(default=False)
    missed: Mapping[str, str] = field(default_factory=dict)


class ChannelAdapter(Protocol):
    @property
    def spec(self) -> ChannelSpec: ...

    def external_id(self, credential: Credential) -> str: ...

    async def verify(self, credential: Credential) -> None: ...

    async def listen(
        self,
        credential: Credential,
        on_message: Callable[[RawMessage], Awaitable[None]],
        on_alive: Callable[[], Awaitable[None]],
    ) -> None: ...

    def normalize(self, raw: RawMessage) -> InboundContent: ...

    async def send(
        self, credential: Credential, target: Target, title: str, text: str
    ) -> SendResult: ...

    async def find(self, credential: Credential, phone: str) -> str | None: ...

    async def notify(
        self, credential: Credential, peers: Sequence[str], title: str, text: str
    ) -> SendResult: ...

    async def aclose(self) -> None: ...
