from __future__ import annotations

from collections.abc import Collection, Sequence
from typing import Any
from uuid import UUID

from atlas_base import utcnow
from atlas_notices import Notices
from sqlalchemy.ext.asyncio import AsyncSession

from ..errors import Conflict, Invalid
from ..i18n import t
from ..notices import NODE_PENDING
from ..outbound import acting_as
from ..process.models import ProcessNode
from ..process.port import WorkOrder
from ..process.service import ProcessService
from ..process.status import NodeStatus, ProcessStatus
from .atlas import AtlasSessions
from .brief import BriefRenderer
from .models import Instruction, NodeSession, SessionState
from .repository import SessionRepository

__all__ = ["NodeCollab"]


class NodeCollab:
    def __init__(
        self,
        session: AsyncSession,
        process: ProcessService,
        atlas: AtlasSessions,
        notices: Notices,
    ) -> None:
        self.session = session
        self.repo = SessionRepository(session)
        self.process = process
        self.atlas = atlas
        self.notices = notices

    async def sessions_of(self, node_uuids: Collection[UUID]) -> dict[UUID, NodeSession]:
        return await self.repo.of_nodes(node_uuids)

    async def session_of(self, node_uuid: UUID) -> NodeSession | None:
        return (await self.sessions_of([node_uuid])).get(node_uuid)

    async def node_of_thread(self, thread_id: str) -> NodeSession | None:
        if not thread_id:
            return None
        return await self.repo.by_thread(thread_id)

    async def _ensure(self, nodes: Sequence[ProcessNode]) -> dict[UUID, NodeSession]:
        out = await self.sessions_of([n.uuid for n in nodes])
        for node in nodes:
            ns = out.get(node.uuid)
            if ns is None:
                out[node.uuid] = ns = NodeSession(
                    node_uuid=node.uuid,
                    process_uuid=node.process_uuid,
                    atlas_agent_id=node.atlas_agent_id,
                )
                self.repo.add(ns)
            elif ns.atlas_agent_id is None and node.atlas_agent_id:
                ns.atlas_agent_id = node.atlas_agent_id
        await self.session.flush()
        return out

    async def _cancel_work(self, sessions: Collection[NodeSession]) -> None:
        if not sessions:
            return
        await self.repo.cancel_queued([ns.uuid for ns in sessions])
        for ns in sessions:
            if ns.last_run_id:
                ns.cancel_pending = True
                self.notices.after_commit(self.session, NODE_PENDING, ns.node_uuid)

    async def kickoff(self, orders: Sequence[tuple[ProcessNode, WorkOrder]]) -> None:
        sessions = await self._ensure([node for node, _ in orders])
        for node, order in orders:
            ns = sessions[node.uuid]
            ns.state, ns.taken_by = "active", None
            self.repo.add(
                Instruction(
                    session_uuid=ns.uuid,
                    kind="kickoff" if order.round <= 1 else "revise",
                    round=order.round,
                    text=BriefRenderer.render(order),
                    note=order.feedback,
                )
            )
            self.notices.after_commit(self.session, NODE_PENDING, node.uuid)

    async def freeze(self, node: ProcessNode) -> None:
        await self._halt([node], "frozen")

    async def stop(self, nodes: Sequence[ProcessNode]) -> None:
        await self._halt(nodes, "stopped")

    async def _halt(self, nodes: Sequence[ProcessNode], state: SessionState) -> None:
        sessions = (await self.sessions_of([n.uuid for n in nodes])).values()
        for ns in sessions:
            ns.state = state
        await self._cancel_work(sessions)

    @staticmethod
    def can_send(node: ProcessNode, ns: NodeSession | None) -> bool:
        return (
            node.status == NodeStatus.WORKING
            and ns is not None
            and ns.state == "active"
            and ns.atlas_thread_id is not None
        )

    async def send_human(
        self,
        process_uuid: UUID,
        node_id: str,
        content: list[dict[str, Any]],
        *,
        author: UUID,
        idem: str,
    ) -> str:
        text = "\n".join(
            str(b.get("text") or "") for b in content if b.get("type") == "text"
        ).strip()
        if not content or (not text and not any(b.get("type") != "text" for b in content)):
            raise Invalid("EMPTY_MESSAGE", t("chat.empty"))
        proc = await self.process.get(process_uuid)
        node = await self.process.node(proc, node_id)
        ns = await self.session_of(node.uuid)
        if proc.status != ProcessStatus.RUNNING or node.status != NodeStatus.WORKING:
            raise Conflict("NODE_NOT_WORKING", t("chat.notWorking"))
        if ns is None or ns.atlas_thread_id is None:
            raise Conflict("SESSION_NOT_READY", t("chat.notStarted"))
        if ns.state == "taken_over":
            raise Conflict("NODE_TAKEN_OVER", t("chat.takenOver"))
        if ns.state != "active":
            raise Conflict("NODE_FROZEN", t("chat.inReview"))
        existing = await self.repo.instruction(ns.uuid, _idem_uuid(idem))
        if existing and existing.atlas_run_id:
            return existing.atlas_run_id
        with acting_as(author):
            run_id = await self.atlas.send(ns.atlas_thread_id, content, idem=idem)
        ins = Instruction(
            uuid=_idem_uuid(idem),
            session_uuid=ns.uuid,
            kind="human",
            round=node.round,
            author=author,
            text=text[:20000],
            status="sent",
            atlas_run_id=run_id,
            sent_at=utcnow(),
        )
        await self.process.record(
            proc.uuid, "message.sent", node.node_id, actor=author, run=run_id, text=text[:200]
        )
        self.repo.add(ins)
        ns.last_run_id = run_id
        await self.session.flush()
        return run_id

    async def take_over(self, process_uuid: UUID, node_id: str, *, actor: UUID) -> None:
        proc = await self.process.get(process_uuid, lock=True)
        node = await self.process.node(proc, node_id)
        if proc.status != ProcessStatus.RUNNING or node.status != NodeStatus.WORKING:
            raise Conflict("NODE_NOT_WORKING", t("step.notWorking"))
        ns = (await self._ensure([node]))[node.uuid]
        if ns.state == "taken_over":
            raise Conflict("ALREADY_TAKEN_OVER", t("step.alreadyTaken"))
        if ns.state != "active":
            raise Conflict("NODE_FROZEN", t("step.cantTakeInReview"))
        ns.state, ns.taken_by = "taken_over", actor
        await self._cancel_work([ns])
        self.process.emit(proc, "node.taken_over", node.node_id, actor=actor)
        await self.session.flush()

    async def hand_back(self, process_uuid: UUID, node_id: str, note: str, *, actor: UUID) -> None:
        proc = await self.process.get(process_uuid, lock=True)
        node = await self.process.node(proc, node_id)
        ns = await self.session_of(node.uuid)
        if ns is None or ns.state != "taken_over":
            raise Conflict("NOT_TAKEN_OVER", t("step.notTaken"))
        ns.state, ns.taken_by = "active", None
        self.repo.add(
            Instruction(
                session_uuid=ns.uuid,
                kind="handback",
                round=node.round,
                author=actor,
                text=BriefRenderer.render_handback(node.name, note or "", locale=proc.locale),
            )
        )
        self.notices.after_commit(self.session, NODE_PENDING, node.uuid)
        self.process.emit(
            proc, "node.handed_back", node.node_id, actor=actor, note=(note or "")[:500]
        )
        await self.session.flush()

    async def instructions(self, node_uuid: UUID) -> list[Instruction]:
        ns = await self.session_of(node_uuid)
        if ns is None:
            return []
        return await self.repo.instructions(ns.uuid)


def _idem_uuid(idem: str) -> UUID:
    import uuid as _uuid

    try:
        return UUID(idem)
    except ValueError:
        return _uuid.uuid5(_uuid.NAMESPACE_URL, f"teamflow:human:{idem}")
