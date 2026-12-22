"""集成层：发跟着事务走（含保存点）、处理时进入企业。只执行 select 1，不建表。"""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import AsyncIterator, Callable

import pytest
from atlas_notices import (
    CatchUpReason,
    Notice,
    NoticeKind,
    Notices,
    NoticeScope,
    Signal,
)
from atlas_redis import LocalBroker
from atlas_tenancy import TenantScope, TenantViolation
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

TEAM = Notice("t", "team", NoticeKind.INVALIDATE, NoticeScope.TENANT, "团队", fallback_s=30)
FLOW = Notice("t", "flow", NoticeKind.WAKE, NoticeScope.TENANT, "流程", fallback_s=30)
PLATFORM = Notice(
    "t", "platform", NoticeKind.INVALIDATE, NoticeScope.PLATFORM, "开关", fallback_s=30
)
TENANT = uuid.uuid4()
DATABASE_URL = "postgresql+asyncpg://atlas:atlas@localhost:5433/postgres"


class Other:
    """另一个副本：记下收到的，以及处理时在哪个企业里。"""

    def __init__(self, broker: LocalBroker) -> None:
        self.notices = Notices.local(broker)
        self.got: list[tuple[str, tuple[str, ...], uuid.UUID | None]] = []
        self.caught_up: list[uuid.UUID | None] = []
        for n in (TEAM, FLOW, PLATFORM):
            self.notices.on(n, self._handle, catch_up=self._catch_up)

    async def _handle(self, signal: Signal) -> None:
        self.got.append((signal.notice.name, signal.ids, TenantScope.current()))

    async def _catch_up(self, reason: CatchUpReason) -> None:
        self.caught_up.append(TenantScope.current())


@pytest.fixture
async def world() -> AsyncIterator[tuple[Notices, Other]]:
    broker = LocalBroker()
    here, other = Notices.local(broker), Other(broker)
    # 起的时候带着某个企业：处理时不该继承它
    with TenantScope.enter(uuid.uuid4()):
        here.start()
        other.notices.start()
    await until(lambda: len(other.caught_up) == 3)
    yield here, other
    await here.stop()
    await other.notices.stop()


@pytest.fixture
async def session() -> AsyncIterator[AsyncSession]:
    engine = create_async_engine(DATABASE_URL)
    async with AsyncSession(engine) as s:
        yield s
    await engine.dispose()


async def until(ok: Callable[[], bool]) -> None:
    async with asyncio.timeout(2):
        while not ok():
            await asyncio.sleep(0.005)


async def settle() -> None:
    await asyncio.sleep(0.03)


async def test_sends_after_commit_once_inside_the_tenant(
    world: tuple[Notices, Other], session: AsyncSession
) -> None:
    here, other = world
    a, b = uuid.uuid4(), uuid.uuid4()
    with TenantScope.enter(TENANT):
        await session.execute(text("select 1"))
        here.after_commit(session, TEAM, a)
        here.after_commit(session, TEAM, a, b)
        here.after_commit(session, FLOW, a)
        await settle()
        assert other.got == []  # 还没提交
        await session.commit()
    await until(lambda: len(other.got) == 2)
    assert other.got == [
        ("team", (str(a), str(b)), TENANT),
        ("flow", (str(a),), TENANT),
    ]
    # 补一次不知道是哪个企业漏了，在企业外面执行
    assert other.caught_up == [None, None, None]

    # 下一个事务不会把上一个的再发一遍
    await session.execute(text("select 1"))
    await session.commit()
    await settle()
    assert len(other.got) == 2


async def test_everything_covers_single_ids(
    world: tuple[Notices, Other], session: AsyncSession
) -> None:
    here, other = world
    with TenantScope.enter(TENANT):
        await session.execute(text("select 1"))
        here.after_commit(session, TEAM, "x")
        here.after_commit(session, TEAM)
        here.after_commit(session, TEAM, "y")
        await session.commit()
    await until(lambda: bool(other.got))
    assert other.got == [("team", (), TENANT)]


@pytest.mark.parametrize("how", ["rollback", "close"])
async def test_never_sends_what_was_not_committed(
    world: tuple[Notices, Other], session: AsyncSession, how: str
) -> None:
    here, other = world
    with TenantScope.enter(TENANT):
        await session.execute(text("select 1"))
        here.after_commit(session, TEAM, "lost")
        await (session.rollback() if how == "rollback" else session.close())
        # 同一个会话对象接着用
        await session.execute(text("select 1"))
        here.after_commit(session, TEAM, "kept")
        await session.commit()
    await until(lambda: bool(other.got))
    await settle()
    assert [ids for _, ids, _ in other.got] == [("kept",)]


async def test_savepoints(world: tuple[Notices, Other], session: AsyncSession) -> None:
    here, other = world
    with TenantScope.enter(TENANT):
        await session.execute(text("select 1"))
        here.after_commit(session, TEAM, "outer")
        async with session.begin_nested():
            here.after_commit(session, TEAM, "released")
            async with session.begin_nested():
                here.after_commit(session, TEAM, "inner")
        await settle()
        assert other.got == []  # 保存点释放了，外层还没提交

        with pytest.raises(RuntimeError):
            async with session.begin_nested():
                here.after_commit(session, TEAM, "undone")
                raise RuntimeError("这一步不做了")
        await session.commit()
    await until(lambda: bool(other.got))
    await settle()
    # 回滚的那一段不发，外层登记的不受影响
    assert other.got == [("team", ("outer", "released", "inner"), TENANT)]


async def test_outside_a_transaction_sends_right_away(
    world: tuple[Notices, Other], session: AsyncSession
) -> None:
    here, other = world
    with TenantScope.enter(TENANT):
        here.after_commit(session, TEAM, "now")
        await until(lambda: len(other.got) == 1)
        assert await here.send(PLATFORM, "p")
    await until(lambda: len(other.got) == 2)
    # 平台级的通知不带企业，处理时也不在企业里
    assert other.got[1] == ("platform", ("p",), None)


async def test_tenant_notices_need_a_tenant(
    world: tuple[Notices, Other], session: AsyncSession
) -> None:
    here, _ = world
    with pytest.raises(TenantViolation):
        await here.send(TEAM, "x")
    with pytest.raises(TenantViolation):
        here.after_commit(session, TEAM, "x")


async def test_wait_for_within_current_tenant(world: tuple[Notices, Other]) -> None:
    here, other = world
    state: dict[str, str] = {}

    async def look() -> str | None:
        return state.get("f")

    async def wait() -> str | None:
        with TenantScope.enter(TENANT):
            return await other.notices.wait_for(FLOW, "f", look, timeout_s=5)

    waiting = asyncio.create_task(wait())
    await settle()
    state["f"] = "done"
    with TenantScope.enter(TENANT):
        await here.send(FLOW, "f")
    assert await asyncio.wait_for(waiting, 1) == "done"
