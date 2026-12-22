"""续跑前后的查询一次问完：一批等着的审批、SubAgent，查库次数不随个数增长（事务内，最后回滚）。"""

from __future__ import annotations

import uuid
from typing import Any

from atlas_agent.approval.service import ApprovalService
from atlas_agent.db.models import Approval, Message, Run, Thread
from atlas_agent.db.session import get_engine, get_sessionmaker
from atlas_agent.domain.workspace_layout import DEFAULT_WORKSPACE_DIR
from atlas_agent.services.subagent import subagent_results
from sqlalchemy import event


class _Statements:
    """这段代码发了几条 SQL。"""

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
                for text in ("先说一句", f"结论 {i}"):
                    session.add(
                        Message(
                            thread_uuid=thread.thread_uuid,
                            run_uuid=run.run_uuid,
                            role="assistant",
                            content=_text(text),
                        )
                    )
                    await session.flush()
            tokens = [str(r.run_uuid) for r in runs]
            lost = str(uuid.uuid4())
            with _Statements() as few:
                await subagent_results(session, tokens[:1])
            with _Statements() as many:
                out = await subagent_results(session, [*tokens, lost, "不是编号"])
            assert len(many) == len(few)
            assert out[tokens[0]].startswith("结论 0")
            assert "以 failed 结束：断了" in out[tokens[1]] and "结论 1" in out[tokens[1]]
            assert out[tokens[2]] == "助手2 尚未结束（状态 running），本轮拿不到它的结论。"
            assert out[tokens[3]].startswith("结论 3")
            assert "记录丢失" in out[lost] and "无法解析" in out["不是编号"]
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
