"""TaskGraph：任务和上下游组成的图。开批次时整个抄下来。"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from uuid import UUID

from .model import ReadMode, TableInfo, TaskKind

__all__ = ["CatalogProblem", "TaskGraph", "TaskInfo"]


class CatalogProblem(Exception):
    """加工定义或上下游有问题：不合规就不启动，不带着错的定义跑。"""


@dataclass(frozen=True)
class TaskInfo:
    task_uuid: UUID
    code: str
    kind: TaskKind
    table: TableInfo
    topic_uuid: UUID | None = None
    source_uuid: UUID | None = None
    export_view: str | None = None
    read_mode: ReadMode | None = None
    time_column: str | None = None
    #: 上游任务
    upstreams: frozenset[UUID] = frozenset()
    #: SQL 里用到、但现在没有任务产出的表
    absent: tuple[str, ...] = field(default=())


class TaskGraph:
    def __init__(self, tasks: Iterable[TaskInfo]) -> None:
        self.tasks: Mapping[UUID, TaskInfo] = {t.task_uuid: t for t in tasks}
        self._down: dict[UUID, set[UUID]] = {u: set() for u in self.tasks}
        for t in self.tasks.values():
            for up in t.upstreams:
                self._down[up].add(t.task_uuid)
        self.assert_acyclic()

    def __len__(self) -> int:
        return len(self.tasks)

    def by_code(self, code: str) -> TaskInfo | None:
        return next((t for t in self.tasks.values() if t.code == code), None)

    def upstreams(self, task_uuid: UUID) -> frozenset[UUID]:
        return self.tasks[task_uuid].upstreams

    def downstreams(self, picked: Iterable[UUID]) -> set[UUID]:
        """全部下游（一层层往下），不含自己。"""
        start = set(picked)
        found: set[UUID] = set()
        todo = list(start)
        while todo:
            for d in self._down.get(todo.pop(), ()):
                if d not in found:
                    found.add(d)
                    todo.append(d)
        return found - start

    def assert_acyclic(self) -> None:
        left = {u: set(t.upstreams) for u, t in self.tasks.items()}
        while left:
            ready = [u for u, ups in left.items() if not ups]
            if not ready:
                codes = sorted(self.tasks[u].code for u in left)
                raise CatalogProblem(f"任务绕成了圈：{codes}")
            for u in ready:
                del left[u]
            for ups in left.values():
                ups.difference_update(ready)
