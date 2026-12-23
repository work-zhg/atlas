"""流程、节点、评审的状态，和允许怎么变（Demo 式代码排查 2026-12-17 #8）。

★ 状态只在这里定义一次：库里的 CHECK 约束、服务里的判断、迁移表都从这些枚举来，拼错一个
  状态名会直接报错，不会让判断「永远不成立」。
★ 改节点状态一律走 move_node()：迁移表里没有的变化直接抛错（是代码的毛病，不能悄悄写进库）。
  改到同一个状态不算变化（打回时已经是「已打回」的后代再打回一次）。

节点怎么变（process/advancer.py）：

    待开始 ─开工→ 人机协同中 ─提交→ 准出评审中 ─通过→ 待下游准入 ─下游都开工→ 已通过
       └─开准入评审→ 准入评审中 ─通过→ 人机协同中              （没有下游的准出通过直接已通过）
    准出驳回：准出评审中 → 人机协同中（下一轮）
    打回：目标（已准出 / 已通过）→ 人机协同中；它已开始的后代 → 已打回；已打回的按准入重新开始
"""

from __future__ import annotations

from enum import StrEnum
from typing import Protocol

from ..errors import Conflict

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
    PENDING = "pending"  # 待开始
    WORKING = "working"  # 人机协同中
    EXIT_REVIEW = "exit_review"  # 准出评审中
    EXITED = "exited"  # 待下游准入
    ADMIT_REVIEW = "admit_review"  # 准入评审中
    PASSED = "passed"  # 已通过
    RETURNED = "returned"  # 已打回


class ReviewStatus(StrEnum):
    OPEN = "open"
    APPROVED = "approved"
    REJECTED = "rejected"
    CANCELLED = "cancelled"


N = NodeStatus
#: 节点允许的变化：从 → 能到哪些
NODE_TRANSITIONS: dict[NodeStatus, frozenset[NodeStatus]] = {
    N.PENDING: frozenset({N.WORKING, N.ADMIT_REVIEW}),
    N.RETURNED: frozenset({N.WORKING, N.ADMIT_REVIEW}),
    N.ADMIT_REVIEW: frozenset({N.WORKING, N.RETURNED}),
    N.WORKING: frozenset({N.EXIT_REVIEW, N.RETURNED}),
    N.EXIT_REVIEW: frozenset({N.WORKING, N.EXITED, N.PASSED, N.RETURNED}),
    N.EXITED: frozenset({N.PASSED, N.WORKING, N.RETURNED}),
    N.PASSED: frozenset({N.WORKING, N.RETURNED}),
}

#: 已经开过工的（下游都在这里面，上游才算放行完）
STARTED = frozenset({N.WORKING, N.EXIT_REVIEW, N.EXITED, N.PASSED})


class _Node(Protocol):
    """ProcessNode 里这里要用的两个字段（不 import 模型：模型要从这里取 CHECK 约束）。"""

    node_id: str
    status: str


def move_node(node: _Node, to: NodeStatus) -> None:
    """改节点状态。迁移表里没有的变化抛 Conflict。"""
    current = NodeStatus(node.status)
    if to != current and to not in NODE_TRANSITIONS[current]:
        raise Conflict(
            "ILLEGAL_NODE_TRANSITION", f"节点「{node.node_id}」不能从 {current} 变成 {to}"
        )
    node.status = to


def check_in(column: str, values: type[StrEnum]) -> str:
    """CHECK 约束的表达式：status IN ('a','b',…)，从枚举生成。"""
    return f"{column} IN ({','.join(repr(v.value) for v in values)})"
