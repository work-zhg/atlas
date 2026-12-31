from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from uuid import UUID

from atlas_dataviews import Every

from .model import ReadMode, TableInfo, TaskKind

__all__ = ["CatalogProblem", "TaskDef", "TaskGraph"]


class CatalogProblem(Exception):
    pass


@dataclass(frozen=True)
class TaskDef:
    task_uuid: UUID
    code: str
    kind: TaskKind
    table: TableInfo
    topic_uuid: UUID | None = None
    source_uuid: UUID | None = None
    export_view: str | None = None
    read_mode: ReadMode | None = None
    time_column: str | None = None
    upstreams: frozenset[UUID] = frozenset()
    absent: tuple[str, ...] = field(default=())


class TaskGraph:
    def __init__(self, tasks: Iterable[TaskDef]) -> None:
        self.tasks: Mapping[UUID, TaskDef] = {t.task_uuid: t for t in tasks}
        self._down: dict[UUID, set[UUID]] = {u: set() for u in self.tasks}
        for t in self.tasks.values():
            for up in t.upstreams:
                self._down[up].add(t.task_uuid)
        self.assert_acyclic()

    def __len__(self) -> int:
        return len(self.tasks)

    def by_code(self, code: str) -> TaskDef | None:
        return next((t for t in self.tasks.values() if t.code == code), None)

    def upstreams(self, task_uuid: UUID) -> frozenset[UUID]:
        return self.tasks[task_uuid].upstreams

    def downstreams(self, picked: Iterable[UUID]) -> set[UUID]:
        start = set(picked)
        found: set[UUID] = set()
        todo = list(start)
        while todo:
            for d in self._down.get(todo.pop(), ()):
                if d not in found:
                    found.add(d)
                    todo.append(d)
        return found - start

    def live(self) -> list[TaskDef]:
        todo = [t for t in self.tasks.values() if t.table.every is Every.MINUTES]
        found: dict[UUID, TaskDef] = {}
        while todo:
            task = todo.pop()
            if task.task_uuid not in found:
                found[task.task_uuid] = task
                todo += [self.tasks[u] for u in task.upstreams]
        return [t for u, t in self.tasks.items() if u in found]

    def assert_acyclic(self) -> None:
        left = {u: set(t.upstreams) for u, t in self.tasks.items()}
        while left:
            ready = [u for u, ups in left.items() if not ups]
            if not ready:
                codes = sorted(self.tasks[u].code for u in left)
                raise CatalogProblem(f"任务存在循环依赖：{codes}")
            for u in ready:
                del left[u]
            for ups in left.values():
                ups.difference_update(ready)
