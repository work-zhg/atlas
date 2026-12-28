from __future__ import annotations

import asyncio
import uuid
from collections.abc import AsyncIterator
from typing import Any

import httpx
import pytest
from atlas_agent.api.app import create_app
from atlas_agent.auth.service import snapshot_cache
from atlas_agent.auth.uc import UCClient
from atlas_agent.db.session import fetch_one
from atlas_agent.settings import get_settings
from httpx import ASGITransport
from sqlalchemy import select

from tests.fake_uc import TEST_TENANT, FakeUC

SPEC = {"system_prompt": "p", "model": {"model": "claude-opus-5"}, "tool_names": []}
TEXT = {"content": [{"type": "text", "text": "hi"}]}


class _NoopExecutor:
    def __init__(self) -> None:
        self.cancelled: list[Any] = []

    async def dispatch(self, run_id: Any) -> None:
        return None

    async def cancel(self, run_id: Any) -> None:
        self.cancelled.append(run_id)


def _app() -> Any:
    app = create_app()
    app.state.executor = _NoopExecutor()
    return app


def _client(app: Any, uid: str | None = None, caller: str = "gateway", **headers: str) -> Any:
    h = {"X-Caller-App": caller, **headers}
    if uid:
        h["X-Uid"] = uid
    return httpx.AsyncClient(transport=ASGITransport(app=app), base_url="http://test", headers=h)


async def _agent(c: httpx.AsyncClient, *, enable: bool = False) -> str:
    r = await c.post(
        "/v1/agents", json={"slug": f"a-{uuid.uuid4().hex[:8]}", "name": "测试", "spec": SPEC}
    )
    assert r.status_code == 201, r.text
    aid = r.json()["id"]
    if enable:
        ok = await c.post(f"/v1/agents/{aid}/status", json={"status": "enabled"})
        assert ok.status_code == 200, ok.text
    return aid


async def test_threads_are_isolated_by_owner() -> None:
    app = _app()
    alice, bob = str(uuid.uuid4()), str(uuid.uuid4())
    async with _client(app, alice) as a, _client(app, bob) as b:
        aid = await _agent(a)
        t = (await a.post("/v1/threads", json={"agent_id": aid, "title": "a 的会话"})).json()
        assert t["source_app"] is None and t["memory"] == "on"
        assert (await b.get(f"/v1/threads/{t['id']}")).status_code == 404
        assert (await b.patch(f"/v1/threads/{t['id']}", json={"title": "x"})).status_code == 404
        assert (await b.get(f"/v1/threads/{t['id']}/messages")).status_code == 404
        assert (await b.get(f"/v1/threads/{t['id']}/files")).status_code == 404
        assert (await b.post(f"/v1/threads/{t['id']}/runs", json=TEXT)).status_code == 404
        assert (await b.delete(f"/v1/threads/{t['id']}")).status_code == 404
        assert [x["id"] for x in (await a.get("/v1/threads")).json()["data"]] == [t["id"]]
        assert (await b.get("/v1/threads")).json()["data"] == []
        assert (await a.get(f"/v1/threads/{t['id']}")).status_code == 200


async def test_business_app_threads() -> None:
    from atlas_agent.db.models import Run
    from atlas_agent.db.session import get_sessionmaker

    app = _app()
    li, wang = str(uuid.uuid4()), str(uuid.uuid4())
    async with _client(app, li) as admin:
        aid = await _agent(admin, enable=True)

    async with _client(app, li, "teamflow") as tf_li, _client(app, wang, "teamflow") as tf_wang:
        t = (await tf_li.post("/v1/threads", json={"agent_id": aid, "title": "节点"})).json()
        assert t["source_app"] == "teamflow"
        assert t["memory"] == "off"
        assert (await tf_wang.get(f"/v1/threads/{t['id']}")).status_code == 200
        r = await tf_wang.post(
            f"/v1/threads/{t['id']}/runs", json=TEXT, headers={"Idempotency-Key": "k1"}
        )
        assert r.status_code == 202, r.text
        run_id = r.json()["run_id"]
        assert (await tf_wang.get(f"/v1/runs/{run_id}")).status_code == 200
        on = await tf_li.post("/v1/threads", json={"agent_id": aid, "memory": "on"})
        assert on.json()["memory"] == "on"

    async with _client(app, li) as gw_li, _client(app, wang) as gw_wang:
        assert t["id"] in [x["id"] for x in (await gw_li.get("/v1/threads")).json()["data"]]
        assert (await gw_li.get(f"/v1/threads/{t['id']}/messages")).status_code == 200
        r = await gw_li.post(f"/v1/threads/{t['id']}/runs", json=TEXT)
        assert r.status_code == 403
        assert (await gw_li.patch(f"/v1/threads/{t['id']}", json={"title": "x"})).status_code == 403
        assert (await gw_li.post(f"/v1/runs/{run_id}/cancel")).status_code == 200
        assert (await gw_wang.get(f"/v1/threads/{t['id']}")).status_code == 404
    async with _client(app, wang, "bench") as bench:
        assert (await bench.get(f"/v1/threads/{t['id']}")).status_code == 404

    async with get_sessionmaker()() as s:
        run = await fetch_one(s, Run, Run.run_uuid == uuid.UUID(run_id))
        assert run is not None and str(run.created_by_uuid) == wang and str(run.auth_uid) == wang


async def test_run_records_auth_uid() -> None:
    from atlas_agent.db.models import Run
    from atlas_agent.db.session import get_sessionmaker

    app = _app()
    me, de = str(uuid.uuid4()), str(uuid.uuid4())
    async with _client(app, me, **{"X-Auth-Uid": de}) as c:
        aid = await _agent(c, enable=True)
        t = (await c.post("/v1/threads", json={"agent_id": aid})).json()
        r = await c.post(f"/v1/threads/{t['id']}/runs", json=TEXT)
        assert r.status_code == 202, r.text
    async with get_sessionmaker()() as s:
        run = await fetch_one(s, Run, Run.run_uuid == uuid.UUID(r.json()["run_id"]))
        assert run is not None and str(run.created_by_uuid) == me and str(run.auth_uid) == de


async def test_thread_delete_removes_dependent_rows() -> None:
    from atlas_agent.db.models import (
        CliSession,
        MemoryBackfill,
        Message,
        MessageFeedback,
        Run,
        Thread,
        ThreadContext,
        ThreadMemory,
    )
    from atlas_agent.db.session import get_sessionmaker
    from sqlalchemy import func, select, update

    app = _app()
    async with _client(app, str(uuid.uuid4())) as c:
        aid = await _agent(c)
        t = (await c.post("/v1/threads", json={"agent_id": aid})).json()
        r = await c.post(f"/v1/threads/{t['id']}/runs", json=TEXT)
        assert r.status_code == 202
        tid, rid = uuid.UUID(t["id"]), uuid.UUID(r.json()["run_id"])

        async with get_sessionmaker()() as s:
            root = await fetch_one(s, Thread, Thread.thread_uuid == tid)
            assert root is not None
            child, grandchild = uuid.uuid4(), uuid.uuid4()
            for me, parent in ((child, tid), (grandchild, child)):
                s.add(
                    Thread(
                        thread_uuid=me,
                        agent_uuid=root.agent_uuid,
                        created_by_uuid=root.created_by_uuid,
                        title="子",
                        parent_thread_uuid=parent,
                        root_thread_uuid=tid,
                        subagent_name="coder",
                        workspace_dir=root.workspace_dir,
                    )
                )
            for one in (tid, child, grandchild):
                s.add(ThreadContext(thread_uuid=one, compact_count=0, failure_count=0))
            s.add(CliSession(thread_uuid=grandchild, agent_session_id="s-1"))
            await s.commit()

        assert (await c.delete(f"/v1/threads/{t['id']}")).status_code == 409
        async with get_sessionmaker()() as s:
            await s.execute(update(Run).where(Run.run_uuid == rid).values(status="suspended"))
            await s.commit()
        assert (await c.delete(f"/v1/threads/{t['id']}")).status_code == 204
        assert app.state.executor.cancelled == [rid]

    tree = [tid, child, grandchild]
    async with get_sessionmaker()() as s:
        for model in (
            Thread,
            Message,
            Run,
            ThreadContext,
            CliSession,
            MessageFeedback,
            ThreadMemory,
            MemoryBackfill,
        ):
            left = await s.scalar(
                select(func.count()).select_from(model).where(model.thread_uuid.in_(tree))
            )
            assert left == 0, model.__name__


@pytest.fixture
async def uc_app() -> AsyncIterator[tuple[Any, FakeUC]]:
    fake = FakeUC()
    app = _app()
    app.state.uc = UCClient(get_settings(), transport=httpx.MockTransport(fake.handler))
    yield app, fake
    await app.state.uc.aclose()


async def test_uc_identity_headers_and_me(uc_app: tuple[Any, FakeUC]) -> None:
    app, fake = uc_app
    zhang = fake.add("zhang", ["chat:use", "agent:create"])
    outsider = fake.add("outsider", ["chat:use"], can_access=False)
    fake.data_levels[zhang] = {"AtlasAgent": "READ"}

    async with _client(app) as anon:
        assert (await anon.get("/v1/threads")).status_code == 401
        assert (await anon.get("/v1/models")).status_code == 401
        assert (await anon.get("/v1/me", headers={"X-User-Id": zhang})).status_code == 401
    async with _client(app, outsider) as o:
        assert (await o.get("/v1/me")).status_code == 403

    async with _client(app, zhang, **{"X-Tenant-Id": str(uuid.uuid4())}) as wrong:
        assert (await wrong.get("/v1/me")).status_code == 401

    tenant = TEST_TENANT
    async with _client(app, zhang, **{"X-Tenant-Id": tenant}) as c:
        me = (await c.get("/v1/me")).json()
        assert me["account"] == "zhang" and me["dept"] == "研发部"
        assert "agent:create" in me["operations"]
        assert me["data_levels"] == {
            "AtlasAgent": "READ",
            "AtlasKnowledgeBase": "NONE",
        }
        assert fake.seen[-1] == {"x-uid": zhang, "x-auth-uid": zhang, "x-tenant-id": tenant}
        aid = await _agent(c)
        t = (await c.post("/v1/threads", json={"agent_id": aid})).json()
        assert t["memory"] == "on"


async def test_uc_operations_follow_auth_uid(uc_app: tuple[Any, FakeUC]) -> None:
    app, fake = uc_app
    builder = fake.add("builder", ["chat:use", "agent:create"])
    member = fake.add("member", ["chat:use"])

    async with _client(app, builder) as b, _client(app, member) as m:
        aid = await _agent(b)
        r = await m.post("/v1/agents", json={"slug": "m", "name": "m", "spec": SPEC})
        assert r.status_code == 403
        assert (await m.patch(f"/v1/agents/{aid}", json={"name": "改"})).status_code == 404
        assert (await b.patch(f"/v1/agents/{aid}", json={"name": "改"})).status_code == 200

    async with _client(app, member, **{"X-Auth-Uid": builder}) as on_behalf:
        r = await on_behalf.post(
            "/v1/agents", json={"slug": "on-behalf", "name": "ob", "spec": SPEC}
        )
        assert r.status_code == 201, r.text

    fake.snapshots[member]["can_access"] = False
    snapshot_cache.clear()
    async with _client(app, member) as m:
        assert (await m.get("/v1/me")).status_code == 403


async def test_new_user_first_requests_at_once() -> None:
    from atlas_agent.db.models import AppUser
    from atlas_agent.db.session import get_sessionmaker

    fake = FakeUC()
    newbie = fake.add("newbie", ["chat:use"])
    paths: list[str] = []

    def spy(req: httpx.Request) -> httpx.Response:
        paths.append(req.url.path)
        return fake.handler(req)

    app = _app()
    app.state.uc = UCClient(get_settings(), transport=httpx.MockTransport(spy))
    try:
        async with _client(app, newbie) as c:
            rs = await asyncio.gather(*(c.get("/v1/me") for _ in range(6)))
    finally:
        await app.state.uc.aclose()
    assert [r.status_code for r in rs] == [200] * 6, [r.text for r in rs]
    assert paths.count(f"/open/v1/users/{newbie}/authz") == 1
    assert paths.count(f"/open/v1/users/{newbie}") == 1
    async with get_sessionmaker()() as s:
        rows = (
            (await s.execute(select(AppUser).where(AppUser.user_uuid == uuid.UUID(newbie))))
            .scalars()
            .all()
        )
    assert len(rows) == 1 and rows[0].last_seen_at is not None


async def _run_identity(run_id: str) -> tuple[str | None, str | None, str | None]:
    from atlas_agent.db.models import Run
    from atlas_agent.db.session import get_sessionmaker

    async with get_sessionmaker()() as s:
        run = await fetch_one(s, Run, Run.run_uuid == uuid.UUID(run_id))
        assert run is not None
        return str(run.created_by_uuid), str(run.auth_uid), run.auth_subject


async def test_agent_sharing_gates_use(uc_app: tuple[Any, FakeUC]) -> None:
    app, fake = uc_app
    owner = fake.add("owner", ["chat:use", "agent:create"])
    member = fake.add("member", ["chat:use"])
    async with _client(app, owner) as o, _client(app, member) as m:
        aid = await _agent(o, enable=True)
        acl = fake.acl[("AtlasAgent", aid)]
        assert [(a["subject_id"], a["level"]) for a in acl] == [(owner, "OWNER")]
        assert (await o.get(f"/v1/agents/{aid}")).json()["my_level"] == "OWNER"

        assert aid not in [a["id"] for a in (await m.get("/v1/agents")).json()["data"]]
        assert (await m.get(f"/v1/agents/{aid}")).status_code == 404
        assert (await m.post("/v1/threads", json={"agent_id": aid})).status_code == 404

        r = await o.post(
            f"/v1/agents/{aid}/grants",
            json={"level": "READ", "subjects": [{"type": "user", "id": member}]},
        )
        assert r.status_code == 201, r.text
        grants = (await o.get(f"/v1/agents/{aid}/grants")).json()
        assert grants["my_level"] == "OWNER" and len(grants["data"]) == 2
        assert aid in [a["id"] for a in (await m.get("/v1/agents")).json()["data"]]
        t = (await m.post("/v1/threads", json={"agent_id": aid})).json()
        assert (await m.post(f"/v1/threads/{t['id']}/runs", json=TEXT)).status_code == 202
        assert (await m.patch(f"/v1/agents/{aid}", json={"name": "改"})).status_code == 403
        r = await m.post(
            f"/v1/agents/{aid}/grants",
            json={"level": "OWNER", "subjects": [{"type": "user", "id": member}]},
        )
        assert r.status_code == 403
        member_acl = next(a for a in grants["data"] if a["subject"]["id"] == member)
        r = await o.delete(f"/v1/agents/{aid}/grants/{member_acl['id']}")
        assert r.status_code == 204
        r = await m.post(f"/v1/threads/{t['id']}/runs", json=TEXT)
        assert r.status_code == 403


async def test_agents_batch(uc_app: tuple[Any, FakeUC]) -> None:
    app, fake = uc_app
    owner = fake.add("owner", ["chat:use", "agent:create"])
    member = fake.add("member", ["chat:use"])
    async with _client(app, owner) as o, _client(app, member) as m:
        shared = [await _agent(o, enable=True) for _ in range(3)]
        hidden = await _agent(o, enable=True)
        for aid in shared:
            fake.share("AtlasAgent", aid, member, "READ")

        async def fetch(ids: list[str]) -> list[dict[str, Any]]:
            r = await m.post("/v1/agents/batch", json={"ids": ids})
            assert r.status_code == 200, r.text
            return r.json()["data"]

        assert [a["id"] for a in await fetch(shared[:1])] == shared[:1]
        fake.calls.clear()
        got = await fetch([shared[2], hidden, str(uuid.uuid4()), shared[0], shared[1]])
        assert [a["id"] for a in got] == [shared[2], shared[0], shared[1]]
        assert {a["my_level"] for a in got} == {"READ"} and got[0]["skills"] == []
        assert fake.calls["data-permissions/check/batch"] == 1
        too_many = {"ids": [str(uuid.uuid4()) for _ in range(201)]}
        assert (await m.post("/v1/agents/batch", json=too_many)).status_code == 422


async def test_agents_share_use(uc_app: tuple[Any, FakeUC]) -> None:
    app, fake = uc_app
    owner = fake.add("owner", ["chat:use", "agent:create"])
    other = fake.add("other", ["chat:use", "agent:create"])
    member = fake.add("member", ["chat:use"])
    async with _client(app, owner) as o, _client(app, other) as x:
        mine = [await _agent(o, enable=True) for _ in range(2)]
        not_mine = await _agent(x, enable=True)
        fake.share("AtlasAgent", mine[1], member, "WRITE")

        async def share(ids: list[str]) -> httpx.Response:
            body = {"agent_ids": ids, "user_ids": [owner, member]}
            return await o.post("/v1/agents/share-use", json=body)

        fake.calls.clear()
        r = await share(mine)
        assert r.status_code == 200 and r.json() == {"granted": 1}, r.text
        assert fake.level("AtlasAgent", mine[0], member) == "READ"
        assert fake.level("AtlasAgent", mine[1], member) == "WRITE"
        assert all(fake.level("AtlasAgent", aid, owner) == "OWNER" for aid in mine)
        assert fake.calls["data-permissions/acl/batch"] == 1
        assert fake.calls["data-permissions/objects/batch"] == 1
        assert (await share(mine)).json() == {"granted": 0}
        assert fake.calls["data-permissions/objects/batch"] == 1

        third = await _agent(o, enable=True)
        assert (await share([third, not_mine])).status_code == 404
        fake.share("AtlasAgent", not_mine, owner, "READ")
        assert (await share([third, not_mine])).status_code == 403
        assert fake.level("AtlasAgent", third, member) == "NONE"
        fake.share("AtlasAgent", not_mine, member, "READ")
        assert (await share([not_mine])).json() == {"granted": 0}


async def test_auth_subject_decides_auth_uid(uc_app: tuple[Any, FakeUC]) -> None:
    app, fake = uc_app
    owner = fake.add("owner", ["chat:use", "agent:create"])
    member = fake.add("member", ["chat:use"])
    async with _client(app, owner) as o, _client(app, member) as m:
        as_user = await _agent(o, enable=True)
        r = await o.post(
            "/v1/agents",
            json={
                "slug": f"a-{uuid.uuid4().hex[:8]}",
                "name": "HR 助手",
                "spec": SPEC,
                "auth_subject": "agent",
            },
        )
        assert r.status_code == 201, r.text
        as_agent = r.json()["id"]
        de = r.json()["digital_employee_uid"]
        assert r.json()["auth_subject"] == "agent" and de in fake.digital
        assert fake.digital[de]["name"] == "🤖 HR 助手" and fake.digital[de]["owner_id"] == owner
        assert (await o.get(f"/v1/agents/{as_user}")).json()["digital_employee_uid"]
        assert (
            await o.post(f"/v1/agents/{as_agent}/status", json={"status": "enabled"})
        ).is_success
        for aid in (as_user, as_agent):
            fake.share("AtlasAgent", aid, member, "READ")

        async def run_as(c: httpx.AsyncClient, aid: str) -> str:
            t = (await c.post("/v1/threads", json={"agent_id": aid})).json()
            r = await c.post(f"/v1/threads/{t['id']}/runs", json=TEXT)
            assert r.status_code == 202, r.text
            return r.json()["run_id"]

        assert await _run_identity(await run_as(m, as_user)) == (member, member, "user")
        assert await _run_identity(await run_as(m, as_agent)) == (member, de, "agent")
        assert await _run_identity(await run_as(o, as_agent)) == (owner, de, "agent")

        ident = (await m.get(f"/v1/agents/{as_agent}/identity")).json()
        assert ident["auth_subject"] == "agent" and ident["digital_employee"]["id"] == de

        fake.share("AtlasAgent", as_agent, member, "WRITE")
        fake.share("AtlasAgent", as_user, member, "WRITE")
        assert (await m.patch(f"/v1/agents/{as_user}", json={"name": "改"})).status_code == 200
        assert (await m.patch(f"/v1/agents/{as_agent}", json={"name": "改"})).status_code == 403
        r = await m.put(f"/v1/agents/{as_agent}/auth-subject", json={"auth_subject": "user"})
        assert r.status_code == 403
        r = await o.put(f"/v1/agents/{as_agent}/auth-subject", json={"auth_subject": "user"})
        assert r.status_code == 200 and r.json()["auth_subject"] == "user"
        assert await _run_identity(await run_as(m, as_agent)) == (member, member, "user")


async def test_a_disabled_person_is_told_so_right_away(
    uc_app: tuple[Any, FakeUC], monkeypatch: pytest.MonkeyPatch
) -> None:
    from atlas_agent.api.v1 import auth as auth_api

    monkeypatch.setattr(auth_api, "_FRESH_S", 0.0)
    app, fake = uc_app
    owner = fake.add("owner", ["chat:use", "agent:create"])
    member = fake.add("member", ["chat:use"])
    tenant = {"X-Tenant-Id": TEST_TENANT}
    async with _client(app, owner, **tenant) as o, _client(app, member, **tenant) as m:
        aid = await _agent(o, enable=True)
        fake.share("AtlasAgent", aid, member, "READ")
        tid = (await m.post("/v1/threads", json={"agent_id": aid})).json()["id"]

        fake.acl.clear()
        r = await m.post(f"/v1/threads/{tid}/runs", json=TEXT)
        assert (r.status_code, r.json()["code"]) == (403, "FORBIDDEN")

        fake.users["member"]["status"] = "disabled"
        r = await m.post(f"/v1/threads/{tid}/runs", json=TEXT)
        assert (r.status_code, r.json()["code"]) == (401, "ACCOUNT_DISABLED")
        assert (await m.get("/v1/me")).status_code == 401

        fake.users["member"]["status"] = "active"
        assert (await m.get("/v1/me")).status_code == 200
        fake.users["member"]["status"] = "disabled"
        assert (await m.get("/v1/me")).status_code == 401
        assert (await m.get("/v1/me")).status_code == 401


async def test_access_works_as_soon_as_it_is_granted(uc_app: tuple[Any, FakeUC]) -> None:
    app, fake = uc_app
    member = fake.add("member", ["chat:use"])
    fake.snapshots[member]["can_access"] = False
    async with _client(app, member) as m:
        assert (await m.get("/v1/me")).status_code == 403
        fake.snapshots[member]["can_access"] = True
        assert (await m.get("/v1/me")).status_code == 200


async def test_an_archived_agent_takes_no_new_messages(uc_app: tuple[Any, FakeUC]) -> None:
    app, fake = uc_app
    owner = fake.add("owner", ["chat:use", "agent:create"])
    async with _client(app, owner) as o:
        aid = await _agent(o, enable=True)
        tid = (await o.post("/v1/threads", json={"agent_id": aid})).json()["id"]
        assert (
            await o.post(f"/v1/agents/{aid}/status", json={"status": "archived"})
        ).status_code == 200
        r = await o.post("/v1/threads", json={"agent_id": aid})
        assert (r.status_code, r.json()["code"]) == (409, "AGENT_ARCHIVED")
        r = await o.post(f"/v1/threads/{tid}/runs", json=TEXT)
        assert (r.status_code, r.json()["code"]) == (409, "AGENT_ARCHIVED")
        thread = (await o.get(f"/v1/threads/{tid}")).json()
        assert (thread["status"], thread["agent_status"]) == ("active", "archived")

        await o.post(f"/v1/agents/{aid}/status", json={"status": "enabled"})
        assert (await o.post(f"/v1/threads/{tid}/runs", json=TEXT)).status_code == 202


async def test_digital_employee_follows_agent(uc_app: tuple[Any, FakeUC]) -> None:
    app, fake = uc_app
    owner = fake.add("owner", ["chat:use", "agent:create"])
    async with _client(app, owner) as o:
        aid = await _agent(o)
        de = (await o.get(f"/v1/agents/{aid}")).json()["digital_employee_uid"]
        assert (await o.patch(f"/v1/agents/{aid}", json={"name": "新名字"})).status_code == 200
        assert fake.digital[de]["name"] == "🤖 新名字"
        assert (await o.delete(f"/v1/agents/{aid}")).status_code == 200
        assert fake.digital[de]["status"] == "disabled"
        r = await o.post(f"/v1/agents/{aid}/status", json={"status": "enabled"})
        assert r.status_code == 200 and fake.digital[de]["status"] == "active"


async def test_backfill_existing_agents() -> None:
    from atlas_agent.auth.backfill import backfill_agent_identity
    from atlas_agent.db.models import Agent
    from atlas_agent.db.session import get_sessionmaker

    fake = FakeUC()
    owner = fake.add("owner", ["chat:use", "agent:create"])
    async with get_sessionmaker()() as s:
        enabled = Agent(
            slug=f"e-{uuid.uuid4().hex[:8]}",
            name="已启用",
            status="enabled",
            created_by_uuid=uuid.UUID(owner),
        )
        draft = Agent(
            slug=f"d-{uuid.uuid4().hex[:8]}",
            name="草稿",
            status="draft",
            created_by_uuid=uuid.UUID(owner),
        )
        s.add_all([enabled, draft])
        await s.commit()
        ids = (str(enabled.agent_uuid), str(draft.agent_uuid))

    uc = UCClient(get_settings(), transport=httpx.MockTransport(fake.handler))
    try:
        out = await backfill_agent_identity(uc)
        assert out["failed"] == [] and out["digital_created"] == 2 and out["registered"] == 2
        assert fake.calls["data-permissions/acl/batch"] == 1
        assert fake.calls["data-permissions/objects/batch"] == 1
        e_acl = {
            (a["subject_type"], a["subject_id"], a["level"])
            for a in fake.acl[("AtlasAgent", ids[0])]
        }
        assert e_acl == {("USER", owner, "OWNER"), ("DEPT", fake.root_dept, "READ")}
        assert [a["level"] for a in fake.acl[("AtlasAgent", ids[1])]] == ["OWNER"]
        again = await backfill_agent_identity(uc)
        assert again["digital_created"] == 0 and again["registered"] == 0
    finally:
        await uc.aclose()
    async with get_sessionmaker()() as s:
        rows = list(
            await s.scalars(select(Agent).where(Agent.agent_uuid.in_([uuid.UUID(i) for i in ids])))
        )
        assert all(a.digital_employee_uid is not None and a.auth_subject == "user" for a in rows)
