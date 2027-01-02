from __future__ import annotations

import uuid
from typing import Any

from atlas_agent.approval.service import ApprovalService
from atlas_agent.db.models import Approval, Run, Thread
from atlas_agent.db.session import get_engine, get_sessionmaker
from atlas_agent.domain.workspace_layout import DEFAULT_WORKSPACE_DIR
from atlas_agent.repositories.ledger import LedgerRepository
from atlas_agent.services.subagent import SubAgentResult
from atlas_engine.contracts import EntryKind
from atlas_engine.contracts.ledger import Entry
from sqlalchemy import event


class _Statements:
    def __enter__(self) -> list[str]:
        self.seen: list[str] = []
        event.listen(get_engine().sync_engine, "before_cursor_execute", self._count)
        return self.seen

    def __exit__(self, *_: object) -> None:
        event.remove(get_engine().sync_engine, "before_cursor_execute", self._count)

    def _count(self, _conn: object, _cursor: object, statement: str, *_: object) -> None:
        self.seen.append(statement)


def _text(text: str) -> list[dict[str, Any]]:
    return [{"type": "text", "text": text}]


async def test_subagent_conclusions_are_read_together() -> None:
    async with get_sessionmaker()() as session:
        try:
            agent, version = uuid.uuid4(), uuid.uuid4()
            runs: list[Run] = []
            for i, status in enumerate(("succeeded", "failed", "running", "succeeded")):
                thread = Thread(
                    agent_uuid=agent,
                    created_by_uuid=uuid.uuid4(),
                    subagent_name=f"助手{i}",
                    workspace_dir=DEFAULT_WORKSPACE_DIR,
                )
                session.add(thread)
                await session.flush()
                run = Run(
                    thread_uuid=thread.thread_uuid,
                    agent_version_uuid=version,
                    status=status,
                    error_message="断了" if status == "failed" else None,
                )
                session.add(run)
                await session.flush()
                runs.append(run)
                await LedgerRepository(session).append(
                    thread.thread_uuid,
                    [
                        Entry(EntryKind.REPLY, _text("先说一句")),
                        Entry(EntryKind.REPLY, _text(f"结论 {i}")),
                    ],
                    run_id=run.run_uuid,
                )
            tokens = [str(r.run_uuid) for r in runs]
            lost = str(uuid.uuid4())
            with _Statements() as few:
                await SubAgentResult.of(session, tokens[:1])
            with _Statements() as many:
                out = await SubAgentResult.of(session, [*tokens, lost, "不是编号"])
            assert len(many) == len(few)
            assert out[tokens[0]]["text"].startswith("结论 0") and not out[tokens[0]]["failed"]
            broken = out[tokens[1]]
            assert broken["failed"] and "断了" in broken["text"] and "结论 1" in broken["text"]
            assert tokens[2] not in out, "还在跑的不算有结论"
            assert out[tokens[3]]["text"].startswith("结论 3")
            assert "记录丢失" in out[lost]["text"] and "无法解析" in out["不是编号"]["text"]
        finally:
            await session.rollback()


async def test_approval_results_are_read_together() -> None:
    async with get_sessionmaker()() as session:
        try:
            run_id = uuid.uuid4()
            rows = [
                Approval(
                    run_uuid=run_id,
                    tool_name="execute",
                    args={},
                    tool_call_id=f"c{i}",
                    status=status,
                    outcome=outcome,
                )
                for i, (status, outcome) in enumerate(
                    [("approved", {"mode": "auto", "别的": 1}), ("pending", None), ("rejected", {})]
                )
            ]
            session.add_all(rows)
            await session.flush()
            approvals = ApprovalService(session)
            tokens = [str(r.approval_uuid) for r in rows]
            lost = str(uuid.uuid4())
            with _Statements() as few:
                await approvals.results(tokens[:1])
            with _Statements() as many:
                out = await approvals.results([*tokens, lost, ""])
            assert len(many) == len(few) == 1
            assert out == {
                tokens[0]: {"status": "approved", "mode": "auto"},
                tokens[1]: {"status": "pending"},
                tokens[2]: {"status": "rejected"},
                lost: {"status": "failed"},
                "": {"status": "failed"},
            }
        finally:
            await session.rollback()
