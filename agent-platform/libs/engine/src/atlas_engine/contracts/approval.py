from __future__ import annotations

import uuid
from collections.abc import Sequence
from typing import Any, Literal, Protocol

__all__ = ["ApprovalGate", "ApprovalState", "Decision", "approval_id_for"]

Decision = Literal["approved", "rejected", "expired"]

ApprovalState = Literal["pending", "approved", "rejected", "expired", "failed"]


class ApprovalGate(Protocol):
    async def check(
        self,
        *,
        approval_id: str,
        tool_name: str,
        args: dict[str, Any],
        kind: str = "tool",
        source: str | None = None,
        reason: str | None = None,
        tool_call_id: str | None = None,
        execution_modes: Sequence[str] | None = None,
    ) -> ApprovalState: ...

    async def withdraw(self, approval_ids: Sequence[str]) -> None: ...


_NS = uuid.UUID("6f9619ff-8b86-d011-b42d-00c04fc964ff")


def approval_id_for(run_id: str, tool_call_id: str) -> str:
    return str(uuid.uuid5(_NS, f"{run_id}:{tool_call_id}"))
