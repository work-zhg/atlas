from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from .credentials import UpstreamCredential
from .problems import AuthHint

if TYPE_CHECKING:
    from .grpc import Method
    from .rest import Operation

__all__ = ["Discovered", "ToolBinding", "UpstreamAuth", "UpstreamSpec", "upstream_targets"]


def upstream_targets(
    kind: str, connection: Mapping[str, Any], credential: Mapping[str, Any] | None = None
) -> list[str]:
    keys = {"mcp": ("url",), "rest": ("base_url", "spec_url"), "grpc": ("address",)}.get(kind, ())
    out = [str(connection[k]) for k in keys if connection.get(k)]
    if credential and credential.get("token_url"):
        out.append(str(credential["token_url"]))
    return out


@dataclass(frozen=True)
class UpstreamSpec:
    kind: str
    connection: Mapping[str, Any]
    credential: UpstreamCredential = field(
        default_factory=lambda: UpstreamCredential.of(None, None)
    )
    descriptor: bytes | None = None
    platform: bool = False

    def targets(self) -> list[str]:
        return upstream_targets(self.kind, self.connection, self.credential.fields)


@dataclass(frozen=True)
class ToolBinding:
    name: str
    mapping: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class UpstreamAuth:
    headers: Mapping[str, str] = field(default_factory=dict)
    query: Mapping[str, str] = field(default_factory=dict)
    metadata: tuple[tuple[str, str], ...] = ()


@dataclass
class Discovered:
    kind: str
    tools: list[dict[str, Any]] = field(default_factory=list)
    operations: list[Operation] = field(default_factory=list)
    methods: list[Method] = field(default_factory=list)
    descriptor: bytes | None = None
    services: list[str] = field(default_factory=list)
    title: str = ""
    about: str = ""
    base_url: str = ""
    wants: AuthHint | None = None
