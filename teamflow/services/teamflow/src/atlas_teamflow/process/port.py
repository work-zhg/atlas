"""NodeWork：流程运行对「节点干活」的全部要求，由节点协作实现（扩展点，倒置依赖）。

都在调用方的事务里排队，事务提交后才真正调 Agent 平台；流程运行不认识 Agent 平台。
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Protocol

from .models import ProcessNode

__all__ = ["NodeWork", "WorkOrder"]


@dataclass(frozen=True)
class WorkOrder:
    """给数字员工的一轮工作单（结构化的；怎么措辞由节点协作决定）。"""

    node_name: str
    instructions: str
    round: int
    #: 流程标题（发起时写的「要做什么」）
    title: str = ""
    #: 上游最近一次提交：[(节点名, [路径])]
    upstream: list[tuple[str, list[str]]] = field(default_factory=list)
    #: 驳回或打回的意见
    feedback: str | None = None
    #: 成员上传的参考资料（路径）
    materials: list[str] = field(default_factory=list)
    #: 流程 id：数字员工调 TeamFlow 的表单工具时作参数 process
    process_id: str = ""
    #: 流程表单：填了的字段 [(名称, 给人看的值)]、这个节点还没填的必填字段、这个节点能改的字段
    #: （None = 不限）。开工那一刻的快照，之后改表单不改它
    form_filled: list[tuple[str, str]] = field(default_factory=list)
    form_missing: list[str] = field(default_factory=list)
    form_editable: list[str] | None = None


class NodeWork(Protocol):
    async def kickoff(self, orders: Sequence[tuple[ProcessNode, WorkOrder]]) -> None:
        """这些节点开工或下一轮：各排一条指令，提交后投递。"""

    async def freeze(self, node: ProcessNode) -> None:
        """评审期间冻结：不再开 run，提交后取消最后开的 run。"""

    async def stop(self, nodes: Sequence[ProcessNode]) -> None:
        """停下（被打回、流程终止）：排着的指令取消，提交后取消最后开的 run。"""
