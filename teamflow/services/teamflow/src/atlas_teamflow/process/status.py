from __future__ import annotations

from enum import StrEnum
from typing import Protocol

from ..errors import Conflict
from ..i18n import t

__all__ = [
    "NODE_TRANSITIONS",
    "STARTED",
    "NodeStatus",
    "ProcessStatus",
    "ReviewStatus",
    "check_in",
    "move_node",
]


class ProcessStatus(StrEnum):
    RUNNING = "running"
    COMPLETED = "completed"
    TERMINATED = "terminated"


class NodeStatus(StrEnum):
    PENDING = "pending"
    WORKING = "working"
    EXIT_REVIEW = "exit_review"
    EXITED = "exited"
    ADMIT_REVIEW = "admit_review"
    PASSED = "passed"
    RETURNED = "returned"


class ReviewStatus(StrEnum):
    OPEN = "open"
    APPROVED = "approved"
    REJECTED = "rejected"
    CANCELLED = "cancelled"


N = NodeStatus
NODE_TRANSITIONS: dict[NodeStatus, frozenset[NodeStatus]] = {
    N.PENDING: frozenset({N.WORKING, N.ADMIT_REVIEW}),
    N.RETURNED: frozenset({N.WORKING, N.ADMIT_REVIEW}),
    N.ADMIT_REVIEW: frozenset({N.WORKING, N.RETURNED}),
    N.WORKING: frozenset({N.EXIT_REVIEW, N.RETURNED}),
    N.EXIT_REVIEW: frozenset({N.WORKING, N.EXITED, N.PASSED, N.RETURNED}),
    N.EXITED: frozenset({N.PASSED, N.WORKING, N.RETURNED}),
    N.PASSED: frozenset({N.WORKING, N.RETURNED}),
}

STARTED = frozenset({N.WORKING, N.EXIT_REVIEW, N.EXITED, N.PASSED})


class _Node(Protocol):
    node_id: str
    status: str


def move_node(node: _Node, to: NodeStatus) -> None:
    current = NodeStatus(node.status)
    if to != current and to not in NODE_TRANSITIONS[current]:
        raise Conflict(
            "ILLEGAL_NODE_TRANSITION",
            t("step.badTransition", node=node.node_id, current=current, to=to),
        )
    node.status = to


def check_in(column: str, values: type[StrEnum]) -> str:
    return f"{column} IN ({','.join(repr(v.value) for v in values)})"
