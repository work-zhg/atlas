from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any
from uuid import UUID

from atlas_base import utcnow

from ..projects.service import RoleTable
from ..space.service import FlowSpaces
from ..structure import FlowStructure
from ..structure.form import Stage
from .events import EventWriter, uids
from .form_values import FormValues
from .models import Process, ProcessNode, ReviewRound, Submission
from .port import NodeWork, WorkOrder
from .repository import ProcessRepository
from .status import STARTED, NodeStatus, ProcessStatus, ReviewStatus, move_node

__all__ = ["Advancer", "Run"]


@dataclass
class Run:
    proc: Process
    structure: dict[str, Any]
    table: RoleTable
    nodes: dict[str, ProcessNode]
    names: Mapping[str, str] = field(default_factory=dict)

    @property
    def deps(self) -> dict[str, list[str]]:
        return FlowStructure(self.structure).deps()

    def spec(self, node: ProcessNode) -> dict[str, Any]:
        return self.structure["nodes"][node.node_id]


class Advancer:
    def __init__(
        self, repo: ProcessRepository, events: EventWriter, spaces: FlowSpaces, work: NodeWork
    ) -> None:
        self._repo = repo
        self._events = events
        self._spaces = spaces
        self._work = work

    async def start(
        self,
        run: Run,
        starting: Sequence[ProcessNode],
        *,
        feedback: str | None = None,
        actor: UUID | None = None,
    ) -> None:
        deps = run.deps
        ups = {run.nodes[u].uuid for n in starting for u in deps.get(n.node_id, [])}
        submitted = await self._repo.latest_submissions(ups)
        materials = await self._repo.materials(run.proc)
        orders: list[tuple[ProcessNode, WorkOrder]] = []
        for n in starting:
            move_node(n, NodeStatus.WORKING)
            n.round += 1
            if n.started_at is None:
                n.started_at = utcnow()
            if n.atlas_agent_id is None:
                n.lock_agent(run.table.agents.get(n.exec_role))
            upstream = [
                (run.nodes[u].name, list(sub.paths))
                for u in deps.get(n.node_id, [])
                if (sub := submitted.get(run.nodes[u].uuid)) is not None
            ]
            orders.append((n, _work_order(run, n, upstream, materials, feedback)))
            self._events.emit(
                run.proc,
                "node.started",
                n.node_id,
                actor=actor,
                round=n.round,
                agent=n.atlas_agent_id,
                to=uids(run.table.members.get(n.exec_role, [])),
            )
        await self._work.kickoff(orders)

    async def advance(self, run: Run) -> None:
        starting, admitting = ready_nodes(run)
        if starting:
            await self.start(run, starting)
            for n in starting:
                self.settle_upstreams(run, n)
        if admitting:
            deps = run.deps
            ups_of = {n.node_id: [run.nodes[u].uuid for u in deps[n.node_id]] for n in admitting}
            submitted = await self._repo.latest_submissions(
                {u for us in ups_of.values() for u in us}
            )
            for n in admitting:
                subs = [submitted[u] for u in ups_of[n.node_id] if u in submitted]
                self.open_review(run, n, "admit", subs)
            await self._repo.flush()
        proc = run.proc
        if run.nodes and all(n.status == NodeStatus.PASSED for n in run.nodes.values()):
            proc.status, proc.finished_at = ProcessStatus.COMPLETED, utcnow()
            await self._spaces.seal(proc.space_uuid)
            self._events.emit(proc, "process.completed", to=[str(proc.started_by)])

    def settle_upstreams(self, run: Run, node: ProcessNode) -> None:
        for u in run.deps.get(node.node_id, []):
            up = run.nodes[u]
            if up.status != NodeStatus.EXITED:
                continue
            downs = FlowStructure(run.structure).downstreams(u)
            if all(run.nodes[d].status in STARTED for d in downs):
                self._pass(run.proc, up)

    def _pass(self, proc: Process, node: ProcessNode) -> None:
        move_node(node, NodeStatus.PASSED)
        node.passed_at = utcnow()
        self._events.emit(proc, "node.passed", node.node_id)

    def open_review(
        self, run: Run, n: ProcessNode, stage: str, submissions: Sequence[Submission]
    ) -> ReviewRound:
        spec = run.spec(n)[stage]
        reviewers: list[UUID] = []
        for role in spec.get("roles") or []:
            reviewers.extend(u for u in run.table.members.get(role, []) if u not in reviewers)
        rr = ReviewRound(
            node_uuid=n.uuid,
            stage=stage,
            round=n.round if stage == "exit" else n.round + 1,
            roles=list(spec.get("roles") or []),
            rule=spec.get("rule", "any"),
            reviewers=uids(reviewers),
            submissions=[str(x.uuid) for x in submissions],
        )
        self._repo.add(rr)
        move_node(n, NodeStatus.EXIT_REVIEW if stage == "exit" else NodeStatus.ADMIT_REVIEW)
        self._events.emit(
            run.proc,
            "review.opened",
            n.node_id,
            stage=stage,
            rule=rr.rule,
            reviewers=len(reviewers),
            to=uids(reviewers),
        )
        return rr

    async def approved(self, run: Run, n: ProcessNode, rr: ReviewRound) -> None:
        rr.close(ReviewStatus.APPROVED)
        self._events.emit(run.proc, "review.approved", n.node_id, stage=rr.stage)
        if rr.stage == "admit":
            await self.start(run, [n])
            self.settle_upstreams(run, n)
        elif FlowStructure(run.structure).downstreams(n.node_id):
            move_node(n, NodeStatus.EXITED)
            self._events.emit(run.proc, "node.exited", n.node_id)
        else:
            self._pass(run.proc, n)
        await self._repo.flush()
        await self.advance(run)

    async def rejected(
        self,
        run: Run,
        n: ProcessNode,
        rr: ReviewRound,
        comment: str,
        return_to: str | None,
        *,
        actor: UUID,
    ) -> None:
        rr.close(ReviewStatus.REJECTED)
        self._events.emit(
            run.proc,
            "review.rejected",
            n.node_id,
            actor=actor,
            stage=rr.stage,
            return_to=return_to,
            comment=comment[:300] or None,
        )
        if return_to:
            await self.send_back(run, n, return_to, comment, actor=actor)
        else:
            await self.start(run, [n], feedback=comment, actor=actor)

    async def cancel_reviews(self, nodes: Collection[ProcessNode]) -> None:
        for rr in (await self._repo.open_reviews([n.uuid for n in nodes])).values():
            rr.close(ReviewStatus.CANCELLED)

    async def send_back(
        self, run: Run, by: ProcessNode, target_id: str, comment: str, *, actor: UUID
    ) -> None:
        target = run.nodes[target_id]
        after = [run.nodes[d] for d in FlowStructure(run.structure).descendants(target_id)]
        await self.cancel_reviews(after)
        stopped: list[ProcessNode] = []
        for d in after:
            if d.status == NodeStatus.PENDING:
                continue
            if d.started_at is not None:
                stopped.append(d)
            move_node(d, NodeStatus.RETURNED)
            d.passed_at = None
        if stopped:
            await self._work.stop(stopped)
        target.passed_at = None
        await self.start(run, [target], feedback=comment, actor=actor)
        self._events.emit(
            run.proc,
            "node.returned",
            target_id,
            actor=actor,
            by=by.node_id,
            comment=comment[:500],
            to=uids(run.table.members.get(target.exec_role, [])),
        )

    async def halt(self, proc: Process, nodes: Collection[ProcessNode]) -> None:
        await self.cancel_reviews(nodes)
        started = [n for n in nodes if n.started_at is not None]
        if started:
            await self._work.stop(started)
        await self._spaces.seal(proc.space_uuid)


def ready_nodes(run: Run) -> tuple[list[ProcessNode], list[ProcessNode]]:
    starting: list[ProcessNode] = []
    admitting: list[ProcessNode] = []
    for nid, ups in run.deps.items():
        n = run.nodes[nid]
        if not ups or n.status not in (NodeStatus.PENDING, NodeStatus.RETURNED):
            continue
        before = [run.nodes[u].status for u in ups]
        if not all(st in (NodeStatus.EXITED, NodeStatus.PASSED) for st in before):
            continue
        if run.spec(n).get("admit") and NodeStatus.EXITED in before:
            admitting.append(n)
        else:
            starting.append(n)
    return starting, admitting


def _work_order(
    run: Run,
    n: ProcessNode,
    upstream: list[tuple[str, list[str]]],
    materials: list[str],
    feedback: str | None,
) -> WorkOrder:
    form = FormValues(run.structure, run.proc.form_values)
    stage = Stage.at(n.node_id)
    editable = form.spec.editable_at(stage)
    return WorkOrder(
        node_name=n.name,
        instructions=run.spec(n).get("instructions") or "",
        round=n.round,
        locale=run.proc.locale,
        title=run.proc.title,
        upstream=upstream,
        feedback=feedback,
        materials=materials,
        process_id=str(run.proc.uuid),
        form_filled=form.filled(run.names),
        form_missing=[f.label for f in form.missing_at(stage)],
        form_editable=None if editable is None else [f.label for f in editable],
    )
