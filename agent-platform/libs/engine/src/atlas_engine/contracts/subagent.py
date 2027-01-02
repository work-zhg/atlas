from __future__ import annotations

from typing import TYPE_CHECKING, Protocol, runtime_checkable

if TYPE_CHECKING:
    from .permission import ApprovalMode

__all__ = ["SubAgentSpawner"]


@runtime_checkable
class SubAgentSpawner(Protocol):
    async def spawn(
        self,
        name: str,
        task: str,
        *,
        call_id: str,
        fresh: bool = False,
        approval_mode: ApprovalMode | None = None,
    ) -> str: ...
