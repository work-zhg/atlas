from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Protocol

from .spec import Discovered, ToolBinding, UpstreamAuth, UpstreamSpec

__all__ = ["Upstream"]


class Upstream(Protocol):
    async def discover(
        self, spec: UpstreamSpec, auth: UpstreamAuth, *, timeout_s: float
    ) -> Discovered: ...

    async def call(
        self,
        spec: UpstreamSpec,
        binding: ToolBinding,
        arguments: Mapping[str, Any],
        auth: UpstreamAuth,
        identity: Mapping[str, str],
    ) -> dict[str, Any]: ...
