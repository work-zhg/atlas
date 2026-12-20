"""节点状态和允许的变化（process/status.py）：非法的变化直接报错，不悄悄写进库。"""

from __future__ import annotations

from dataclasses import dataclass

import pytest
from atlas_teamflow.errors import Conflict
from atlas_teamflow.process.models import ProcessNode
from atlas_teamflow.process.status import NODE_TRANSITIONS, NodeStatus, check_in, move_node


@dataclass
class Node:
    node_id: str
    status: str


def test_every_status_has_its_transitions() -> None:
    assert set(NODE_TRANSITIONS) == set(NodeStatus)


def test_move_node_allows_listed_and_rejects_others() -> None:
    n = Node("prd", NodeStatus.PENDING)
    move_node(n, NodeStatus.WORKING)
    move_node(n, NodeStatus.WORKING)  # 改到同一个状态不算变化
    move_node(n, NodeStatus.EXIT_REVIEW)
    move_node(n, NodeStatus.EXITED)
    move_node(n, NodeStatus.PASSED)
    assert n.status == "passed"
    # 已通过不能直接回到待开始（只能被打回或作为打回目标重做）
    with pytest.raises(Conflict) as info:
        move_node(n, NodeStatus.PENDING)
    assert info.value.code == "ILLEGAL_NODE_TRANSITION"
    # 状态名拼错：直接报错，不会让判断「永远不成立」
    with pytest.raises(ValueError):
        move_node(Node("x", "workin"), NodeStatus.WORKING)


def test_check_constraint_comes_from_the_enum() -> None:
    [check] = [c for c in ProcessNode.__table__.constraints if c.name and "status_enum" in c.name]
    assert str(check.sqltext) == check_in("status", NodeStatus)
