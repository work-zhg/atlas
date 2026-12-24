"""会话登记里的值（c4-model/agent/devicegw/code-devicegw-capability.html）：
SessionBinding、Upstream、SessionToken，以及登记完交回 Agent 服务的 SessionGrant。

★ to_json / of 是 Redis 里的形状，几个网关实例共用、滚动发布时新旧同时在读：只能加字段。
"""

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
    """会话令牌。整个 CLI 会话不变（CLI 启动时读一次）。

    ★ 原文存在登记里：连接器重启后要重新拉起 bridge，下一次开会话流还得再给一次；登记里的真实
      凭据比它更敏感，二者同等保护。
    """

    value: str

    @classmethod
    def issue(cls) -> SessionToken:
        return cls(TOKEN_PREFIX + secrets.token_urlsafe(32))

    @property
    def hash(self) -> str:
        """按它查登记。"""
        return hashlib.sha256(self.value.encode()).hexdigest()


@dataclass(frozen=True)
class Upstream:
    """一个真实上游：地址，加上换给它的凭据和身份头。"""

    id: str
    url: str
    kind: str = ""
    headers: Mapping[str, str] = field(default_factory=dict)

    def to_json(self) -> dict[str, Any]:
        return {"kind": self.kind, "url": self.url, "headers": dict(self.headers)}


@dataclass
class SessionBinding:
    """一个会话的登记：在哪台设备、谁在用、启动参数、真实上游、会话令牌。

    launch 是 Agent 服务给的启动参数，原样存着，开会话流时由 LaunchResolver 变成连接器能用的。
    """

    thread: str
    device: str
    owner: str
    token: SessionToken
    launch: dict[str, Any] = field(default_factory=dict)
    upstreams: dict[str, Upstream] = field(default_factory=dict)

    def same_place(self, device: str, owner: str) -> bool:
        return self.device == device and self.owner == owner

    def refresh(self, launch: dict[str, Any], upstreams: Iterable[Upstream]) -> None:
        """每轮整份覆盖：换 Key、收回授权不用重启 CLI。"""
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
    #: 上游编号 → 它在网关上的地址
    endpoints: dict[str, str]


@dataclass(frozen=True)
class SessionGrant:
    """登记的结果：会话令牌，和每个上游在网关上的地址。"""

    token: str
    endpoints: Mapping[str, str]

    def to_json(self) -> SessionGrantOut:
        return {"token": self.token, "endpoints": dict(self.endpoints)}
