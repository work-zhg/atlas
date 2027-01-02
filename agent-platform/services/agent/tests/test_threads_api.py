from __future__ import annotations

import json
from typing import Any
from uuid import UUID, uuid4

import httpx
import pytest
from atlas_agent.api.app import create_app
from atlas_agent.db.models import Agent, AgentVersion, Message
from atlas_agent.db.session import get_engine, get_sessionmaker
from atlas_agent.repositories.ledger import LedgerRepository
from atlas_agent.repositories.thread import ThreadRepository
from atlas_engine.contracts import EntryKind
from atlas_engine.contracts.ledger import Entry
from atlas_engine.contracts.model import user_says
from httpx import ASGITransport
from sqlalchemy import event, select, update

from tests.fake_uc import AS_USER


@pytest.fixture
async def client() -> httpx.AsyncClient:
    transport = ASGITransport(app=create_app())
    async with httpx.AsyncClient(transport=transport, base_url="http://test", headers=AS_USER) as c:
        yield c


async def make_agent(client: httpx.AsyncClient, slug: str = "analyst") -> str:
    body: dict[str, Any] = {
        "slug": slug,
        "name": "数据分析师",
        "spec": {"system_prompt": "p", "model": {"model": "claude-opus-5"}},
    }
    r = await client.post("/v1/agents", json=body)
    assert r.status_code == 201, r.text
    return r.json()["id"]


async def seed_messages(thread_id: str, n: int) -> None:
    async with get_sessionmaker()() as session:
        said = [
            Entry(
                EntryKind.USER if i % 2 == 0 else EntryKind.REPLY,
                [{"type": "text", "text": f"消息 {i}"}],
            )
            for i in range(n)
        ]
        await LedgerRepository(session).append(UUID(thread_id), said, run_id=None)
        await session.commit()


async def test_create_thread(client: httpx.AsyncClient) -> None:
    aid = await make_agent(client)
    r = await client.post("/v1/threads", json={"agent_id": aid})
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["agent_slug"] == "analyst"
    assert body["status"] == "active"
    assert body["title_source"] == "pending"
    assert body["message_count"] == 0


async def test_created_thread_is_committed_before_the_response_is_sent() -> None:
    app = create_app()
    committed: list[bool] = []

    async def probe(scope: Any, receive: Any, send: Any) -> None:
        async def send_and_check(message: Any) -> None:
            creating = scope["method"] == "POST" and scope["path"] == "/v1/threads"
            if creating and message["type"] == "http.response.body":
                tid = UUID(json.loads(message["body"])["id"])
                async with get_sessionmaker()() as session:
                    committed.append(await ThreadRepository(session).get(tid) is not None)
            await send(message)

        await app(scope, receive, send_and_check)

    transport = ASGITransport(app=probe)
    async with httpx.AsyncClient(transport=transport, base_url="http://test", headers=AS_USER) as c:
        aid = await make_agent(c)
        r = await c.post("/v1/threads", json={"agent_id": aid})
    assert r.status_code == 201, r.text
    assert committed == [True]


async def test_tool_output_with_nul_is_stored_with_a_replacement_character(
    client: httpx.AsyncClient,
) -> None:
    aid = await make_agent(client)
    tid = (await client.post("/v1/threads", json={"agent_id": aid})).json()["id"]
    output = "PK\x03\x04\x00\x00binary\x00tail"
    async with get_sessionmaker()() as session:
        result = {"type": "tool_result", "tool_use_id": "call_1", "content": output}
        await LedgerRepository(session).append(
            UUID(tid), [Entry(EntryKind.RESULTS, [result])], run_id=None
        )
        await session.commit()

    async with get_sessionmaker()() as session:
        [content] = (
            await session.scalars(select(Message.content).where(Message.thread_uuid == UUID(tid)))
        ).all()
    assert content[0]["content"] == output.replace("\x00", "\ufffd")


async def test_create_thread_with_title_marks_manual(client: httpx.AsyncClient) -> None:
    aid = await make_agent(client)
    r = await client.post("/v1/threads", json={"agent_id": aid, "title": "我起的标题"})
    assert r.json()["title_source"] == "manual"


async def test_create_thread_with_unknown_agent_404(client: httpx.AsyncClient) -> None:
    r = await client.post("/v1/threads", json={"agent_id": "00000000-0000-0000-0000-0000000000ff"})
    assert r.status_code == 404
    assert r.json()["code"] == "NOT_FOUND"


async def test_get_and_list_threads(client: httpx.AsyncClient) -> None:
    aid = await make_agent(client)
    tid = (await client.post("/v1/threads", json={"agent_id": aid})).json()["id"]

    assert (await client.get(f"/v1/threads/{tid}")).status_code == 200
    listed = (await client.get("/v1/threads")).json()
    assert [t["id"] for t in listed["data"]] == [tid]
    assert listed["next_cursor"] is None


async def test_batch_returns_own_threads_only(client: httpx.AsyncClient) -> None:
    aid = await make_agent(client)
    mine = [
        (await client.post("/v1/threads", json={"agent_id": aid, "title": t})).json()["id"]
        for t in ("一", "二", "三")
    ]
    assert (await client.delete(f"/v1/threads/{mine[2]}")).status_code == 204
    other = {"X-Uid": str(uuid4())}
    theirs = await client.post("/v1/threads", json={"agent_id": aid}, headers=other)
    assert theirs.status_code == 201, theirs.text
    r = await client.post("/v1/threads/batch", json={"ids": [*mine, theirs.json()["id"]]})
    assert r.status_code == 200, r.text
    assert {t["id"]: (t["title"], t["parent_thread_id"]) for t in r.json()["data"]} == {
        mine[0]: ("一", None),
        mine[1]: ("二", None),
    }
    assert (await client.post("/v1/threads/batch", json={"ids": []})).json() == {"data": []}


async def test_a_thread_tells_what_its_agent_can_quote(client: httpx.AsyncClient) -> None:
    aid, robot = await make_agent(client), uuid4()
    async with get_sessionmaker()() as session:
        version = (await session.scalars(select(AgentVersion))).one()
        version.spec = {**version.spec, "skills": [{"slug": "wiki", "version": 1}]}
        await session.execute(
            update(Agent).values(auth_subject="agent", digital_employee_uid=robot)
        )
        await session.commit()
    tid = (await client.post("/v1/threads", json={"agent_id": aid})).json()["id"]
    one = (await client.get(f"/v1/threads/{tid}")).json()
    assert (one["skills"], one["acts_as"]) == (["wiki"], str(robot))
    (row,) = (await client.get("/v1/threads")).json()["data"]
    assert (row["skills"], row["acts_as"]) == ([], None)


async def test_search_threads_by_title_and_content(client: httpx.AsyncClient) -> None:
    aid = await make_agent(client)
    by_title = (
        await client.post("/v1/threads", json={"agent_id": aid, "title": "CT 报告分析"})
    ).json()
    by_text = (await client.post("/v1/threads", json={"agent_id": aid})).json()
    other = (await client.post("/v1/threads", json={"agent_id": aid, "title": "周报"})).json()
    await seed_messages(by_text["id"], 2)
    async with get_sessionmaker()() as session:
        await LedgerRepository(session).append(
            UUID(by_text["id"]), [user_says("帮我看下这份 CT 影像")], run_id=None
        )
        await session.commit()

    async def found(**params: str) -> set[str]:
        return {t["id"] for t in (await client.get("/v1/threads", params=params)).json()["data"]}

    assert await found(q="ct") == {by_title["id"], by_text["id"]}
    assert await found(q="周报") == {other["id"]}
    assert len(await found(q="数据分析师")) == 3
    assert await found(q="%") == set()
    assert len(await found(origin="direct")) == 3
    assert await found(origin="app") == set()


async def test_rename_sets_title_source_manual(client: httpx.AsyncClient) -> None:
    aid = await make_agent(client)
    tid = (await client.post("/v1/threads", json={"agent_id": aid})).json()["id"]
    assert (await client.get(f"/v1/threads/{tid}")).json()["title_source"] == "pending"

    r = await client.patch(f"/v1/threads/{tid}", json={"title": "Q2 留存归因"})
    assert r.status_code == 200
    assert r.json()["title"] == "Q2 留存归因"
    assert r.json()["title_source"] == "manual"


async def test_archive_thread(client: httpx.AsyncClient) -> None:
    aid = await make_agent(client)
    tid = (await client.post("/v1/threads", json={"agent_id": aid})).json()["id"]
    r = await client.patch(f"/v1/threads/{tid}", json={"status": "archived"})
    assert r.json()["status"] == "archived"

    active = (await client.get("/v1/threads", params={"status": "active"})).json()
    assert active["data"] == []


async def test_delete_thread(client: httpx.AsyncClient) -> None:
    aid = await make_agent(client)
    tid = (await client.post("/v1/threads", json={"agent_id": aid})).json()["id"]
    assert (await client.delete(f"/v1/threads/{tid}")).status_code == 204
    assert (await client.get(f"/v1/threads/{tid}")).status_code == 404


async def test_messages_are_newest_first(client: httpx.AsyncClient) -> None:
    aid = await make_agent(client)
    tid = (await client.post("/v1/threads", json={"agent_id": aid})).json()["id"]
    await seed_messages(tid, 5)

    body = (await client.get(f"/v1/threads/{tid}/messages")).json()
    texts = [m["content"][0]["text"] for m in body["data"]]
    assert texts == ["消息 4", "消息 3", "消息 2", "消息 1", "消息 0"]
    assert body["next_cursor"] is None


async def test_message_cursor_pagination_has_no_gaps_or_dupes(client: httpx.AsyncClient) -> None:
    aid = await make_agent(client)
    tid = (await client.post("/v1/threads", json={"agent_id": aid})).json()["id"]
    await seed_messages(tid, 12)

    seen: list[str] = []
    cursor: str | None = None
    for _ in range(10):
        params = {"limit": 5}
        if cursor:
            params["cursor"] = cursor
        page = (await client.get(f"/v1/threads/{tid}/messages", params=params)).json()
        seen += [m["id"] for m in page["data"]]
        cursor = page["next_cursor"]
        if cursor is None:
            break

    assert cursor is None
    assert len(seen) == 12
    assert len(set(seen)) == 12


async def test_bad_cursor_is_400_not_500(client: httpx.AsyncClient) -> None:
    aid = await make_agent(client)
    tid = (await client.post("/v1/threads", json={"agent_id": aid})).json()["id"]
    r = await client.get(f"/v1/threads/{tid}/messages", params={"cursor": "!!!not-base64"})
    assert r.status_code == 400
    assert r.json()["code"] == "INVALID_CURSOR"


async def test_messages_of_missing_thread_404(client: httpx.AsyncClient) -> None:
    r = await client.get("/v1/threads/00000000-0000-0000-0000-0000000000ff/messages")
    assert r.status_code == 404


async def test_list_does_not_read_whole_agent_configs(client: httpx.AsyncClient) -> None:
    aid = await make_agent(client)
    r = await client.patch(f"/v1/agents/{aid}", json={"name": "经营分析"})
    assert r.status_code == 200, r.text
    created = (await client.post("/v1/threads", json={"agent_id": aid})).json()
    said: list[str] = []

    def note(_conn: Any, _cursor: Any, statement: str, *_: Any) -> None:
        said.append(statement)

    engine = get_engine().sync_engine
    event.listen(engine, "before_cursor_execute", note)
    try:
        r = await client.get("/v1/threads")
    finally:
        event.remove(engine, "before_cursor_execute", note)
    row = next(t for t in r.json()["data"] if t["id"] == created["id"])
    keys = ("agent_id", "agent_slug", "agent_name", "agent_avatar_key", "agent_status")
    assert {k: row[k] for k in keys} == {k: created[k] for k in keys}
    assert row["agent_name"] == "经营分析"
    assert any("FROM thread" in q for q in said) and not any("draft_spec" in q for q in said)
