from __future__ import annotations

from atlas_agent.db.models import Agent, AgentVersion
from atlas_agent.db.session import get_sessionmaker
from atlas_agent.repositories.run import RunRepository
from atlas_agent.repositories.thread import ThreadRepository

USER = "00000000-0000-0000-0000-000000000001"


async def test_archived_threads_are_not_live_unless_a_run_is_unfinished() -> None:
    async with get_sessionmaker()() as s:
        threads = ThreadRepository(s)
        runs = RunRepository(s)
        agent = Agent(slug="reap", name="回收", status="enabled", created_by_uuid=USER)
        s.add(agent)
        await s.flush()
        ver = AgentVersion(agent_uuid=agent.agent_uuid, version=1, spec={}, created_by_uuid=USER)
        s.add(ver)
        await s.flush()
        version = ver.agent_version_uuid
        aid = agent.agent_uuid
        active = await threads.create(agent_id=aid, title="在用", created_by=USER)
        dropped = await threads.create(agent_id=aid, title="fresh 丢弃的", created_by=USER)
        busy = await threads.create(agent_id=aid, title="归档时还在跑", created_by=USER)
        done = await threads.create(agent_id=aid, title="归档且跑完了", created_by=USER)
        for t in (dropped, busy, done):
            await threads.archive_subagent(t)
        await runs.create(thread_id=busy.thread_uuid, agent_version_id=version)
        finished = await runs.create(thread_id=done.thread_uuid, agent_version_id=version)
        finished.status = "succeeded"
        await s.commit()

        live = set(await threads.live_ids())
    assert active.thread_uuid in live
    assert busy.thread_uuid in live
    assert dropped.thread_uuid not in live
    assert done.thread_uuid not in live
