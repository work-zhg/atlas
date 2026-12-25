from __future__ import annotations

import hashlib
import secrets
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any, TypedDict

__all__ = ["SessionBinding", "SessionGrant", "SessionGrantOut", "SessionToken", "Upstream"]

TOKEN_PREFIX = "dst_"


@dataclass(frozen=True)
class SessionToken:
    value: str

    @classmethod
    def issue(cls) -> SessionToken:
        return cls(TOKEN_PREFIX + secrets.token_urlsafe(32))

    @property
    def hash(self) -> str:
        return hashlib.sha256(self.value.encode()).hexdigest()


@dataclass(frozen=True)
class Upstream:
    id: str
    url: str
    kind: str = ""
    headers: Mapping[str, str] = field(default_factory=dict)

    def to_json(self) -> dict[str, Any]:
        return {"kind": self.kind, "url": self.url, "headers": dict(self.headers)}


@dataclass
class SessionBinding:
    thread: str
    device: str
    owner: str
    token: SessionToken
    launch: dict[str, Any] = field(default_factory=dict)
    upstreams: dict[str, Upstream] = field(default_factory=dict)

    def same_place(self, device: str, owner: str) -> bool:
        return self.device == device and self.owner == owner

    def refresh(self, launch: dict[str, Any], upstreams: Iterable[Upstream]) -> None:
        self.launch = launch
        self.upstreams = {u.id: u for u in upstreams}

    def upstream(self, upstream_id: str) -> Upstream | None:
        return self.upstreams.get(upstream_id)

    def to_json(self) -> dict[str, Any]:
        return {
            "thread": self.thread,
            "device": self.device,
            "owner": self.owner,
            "launch": self.launch,
            "upstreams": {k: u.to_json() for k, u in self.upstreams.items()},
            "token": self.token.value,
            "token_hash": self.token.hash,
        }

    @classmethod
    def of(cls, raw: Mapping[str, Any]) -> SessionBinding:
        return cls(
            thread=raw["thread"],
            device=raw["device"],
            owner=raw["owner"],
            token=SessionToken(raw["token"]),
            launch=raw["launch"],
            upstreams={
                k: Upstream(k, u["url"], u.get("kind", ""), u.get("headers") or {})
                for k, u in raw["upstreams"].items()
            },
        )


class SessionGrantOut(TypedDict):
    token: str
    endpoints: dict[str, str]


@dataclass(frozen=True)
class SessionGrant:
    token: str
    endpoints: Mapping[str, str]

    def to_json(self) -> SessionGrantOut:
        return {"token": self.token, "endpoints": dict(self.endpoints)}
