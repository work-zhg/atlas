from __future__ import annotations

import json
from uuid import UUID

import httpx
import pytest
from atlas_agent.api.app import create_app
from atlas_agent.db.session import get_sessionmaker
from atlas_agent.providers import knowledge as kb
from atlas_agent.repositories.ledger import LedgerRepository
from atlas_engine.contracts import EntryKind
from atlas_engine.contracts.ledger import Entry
from atlas_engine.contracts.spec import KnowledgeSpec
from httpx import ASGITransport

from tests.fake_uc import AS_USER


@pytest.fixture
async def client() -> httpx.AsyncClient:
    app = create_app()
    await app.state.runtime_config.config.register()
    transport = ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test", headers=AS_USER) as c:
        yield c


async def _agent(client: httpx.AsyncClient, slug: str = "general", *, enable: bool = True) -> str:
    r = await client.post(
        "/v1/agents",
        json={
            "slug": slug,
            "name": "通用助手",
            "spec": {"system_prompt": "p", "model": {"model": "claude-opus-5"}},
        },
    )
    assert r.status_code == 201, r.text
    agent_id = r.json()["id"]
    if enable:
        r = await client.post(f"/v1/agents/{agent_id}/status", json={"status": "enabled"})
        assert r.status_code == 200, r.text
    return agent_id


async def test_no_default_agent_is_404(client: httpx.AsyncClient) -> None:
    await client.put("/v1/agents/default", json={"agent_id": None})
    r = await client.get("/v1/agents/default")
    assert r.status_code == 404


async def test_set_then_get_default_agent(client: httpx.AsyncClient) -> None:
    agent_id = await _agent(client)
    r = await client.put("/v1/agents/default", json={"agent_id": agent_id})
    assert r.status_code == 200, r.text
    r = await client.get("/v1/agents/default")
    assert r.status_code == 200, r.text
    assert r.json()["id"] == agent_id
    assert (await client.put("/v1/agents/default", json={"agent_id": None})).status_code == 200
    assert (await client.get("/v1/agents/default")).status_code == 404


async def test_only_enabled_agent_can_be_default(client: httpx.AsyncClient) -> None:
    draft = await _agent(client, "draft-one", enable=False)
    r = await client.put("/v1/agents/default", json={"agent_id": draft})
    assert r.status_code == 400, r.text


async def test_archived_default_falls_back_to_404(client: httpx.AsyncClient) -> None:
    agent_id = await _agent(client)
    await client.put("/v1/agents/default", json={"agent_id": agent_id})
    await client.post(f"/v1/agents/{agent_id}/status", json={"status": "archived"})
    assert (await client.get("/v1/agents/default")).status_code == 404
    await client.put("/v1/agents/default", json={"agent_id": None})


async def _thread_with_answer(client: httpx.AsyncClient) -> tuple[str, str, str]:
    agent_id = await _agent(client, "feedback-agent")
    thread = (await client.post("/v1/threads", json={"agent_id": agent_id})).json()["id"]
    async with get_sessionmaker()() as s:
        question, answer = await LedgerRepository(s).append(
            UUID(thread),
            [
                Entry(EntryKind.USER, [{"type": "text", "text": "hi"}]),
                Entry(EntryKind.REPLY, [{"type": "text", "text": "hello"}]),
            ],
            run_id=None,
        )
        await s.commit()
        return thread, str(question.message_uuid), str(answer.message_uuid)


async def test_feedback_upsert_list_and_remove(client: httpx.AsyncClient) -> None:
    thread, _, answer = await _thread_with_answer(client)
    url = f"/v1/threads/{thread}/messages/{answer}/feedback"

    r = await client.put(url, json={"rating": "up"})
    assert r.status_code == 200, r.text
    r = await client.put(
        url, json={"rating": "down", "reasons": ["inaccurate"], "comment": "数字错了"}
    )
    assert r.status_code == 200, r.text
    listed = (await client.get(f"/v1/threads/{thread}/feedback")).json()["data"]
    assert listed == [
        {"message_id": answer, "rating": "down", "reasons": ["inaccurate"], "comment": "数字错了"}
    ]

    assert (await client.delete(url)).status_code == 204
    assert (await client.get(f"/v1/threads/{thread}/feedback")).json()["data"] == []


async def test_feedback_only_on_assistant_messages(client: httpx.AsyncClient) -> None:
    thread, question, _ = await _thread_with_answer(client)
    r = await client.put(
        f"/v1/threads/{thread}/messages/{question}/feedback", json={"rating": "up"}
    )
    assert r.status_code == 404


def _kb(readable: list[str] | None, seen: list[str]) -> kb.KnowledgeClient:
    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.url.path)
        if readable is None:
            return httpx.Response(503, json={"code": "DEPENDENCY_UNAVAILABLE", "message": "down"})
        body = json.loads(request.content)
        assert body == {"set_ids": None}
        return httpx.Response(
            200,
            json={
                "data": [
                    {"id": d, "name": d, "top_k": 4, "datasets": [{"id": d, "name": d}]}
                    for d in readable
                ]
            },
        )

    return kb.KnowledgeClient("http://kb", transport=httpx.MockTransport(handler))


EVERYONE = KnowledgeSpec(scope="all_readable")


async def test_no_knowledge_sets_asks_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[str] = []
    monkeypatch.setattr(kb, "make_knowledge_client", lambda _s: _kb(["x"], seen))
    got = await kb.KnowledgeService(object()).resolve(KnowledgeSpec())
    assert got.turn is None and got.notices() == [] and seen == []


async def test_all_readable_expands_to_readable_sets(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[str] = []
    ids = [f"ds-{i:02d}" for i in range(25)]
    monkeypatch.setattr(kb, "make_knowledge_client", lambda _s: _kb(ids, seen))
    got = await kb.KnowledgeService(object()).resolve(EVERYONE)
    assert got.turn is not None and got.notices() == []
    assert [s.id for s in got.turn.sets] == ids
    assert seen == ["/v1/knowledge-sets/readable"]


async def test_all_readable_with_nothing_readable_disables_retrieval(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(kb, "make_knowledge_client", lambda _s: _kb([], []))
    got = await kb.KnowledgeService(object()).resolve(EVERYONE)
    assert got.turn is None and got.notices() == []


async def test_all_readable_without_knowledge_service(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(kb, "make_knowledge_client", lambda _s: None)
    got = await kb.KnowledgeService(object()).resolve(EVERYONE)
    assert got.turn is None and got.notices() == []


async def test_all_readable_when_knowledge_down_tells_user(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(kb, "make_knowledge_client", lambda _s: _kb(None, []))
    got = await kb.KnowledgeService(object()).resolve(EVERYONE)
    assert got.turn is None
    [(_, data)] = got.notices()
    assert "知识库" in data["message"]


def test_spec_round_trip_keeps_scope() -> None:
    from atlas_agent.schemas.agent import AgentSpecIn

    spec = AgentSpecIn.model_validate(
        {"model": {"model": "claude-opus-5"}, "knowledge": {"scope": "all_readable"}}
    )
    engine = spec.to_engine(slug="g", name="通用助手")
    engine.validate()
    assert engine.knowledge == KnowledgeSpec(scope="all_readable") and engine.knowledge.enabled


@pytest.fixture
async def run_client() -> httpx.AsyncClient:
    from tests.test_runs_api import make_app

    app = make_app()
    await app.state.runtime_config.config.register()
    transport = ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test", headers=AS_USER) as c:
        yield c


async def test_list_scope_and_my_fields(client: httpx.AsyncClient) -> None:
    agent_id = await _agent(client, "list-mine")
    thread = await client.post("/v1/threads", json={"agent_id": agent_id})
    assert thread.status_code == 201, thread.text

    mine = (await client.get("/v1/agents", params={"scope": "mine"})).json()["data"]
    row = next(a for a in mine if a["id"] == agent_id)
    assert row["mine"] is True
    assert row["my_level"] == "OWNER"
    assert row["last_used_at"] is not None
    assert row["has_draft"] is False

    shared = (await client.get("/v1/agents", params={"scope": "shared"})).json()["data"]
    assert all(a["id"] != agent_id for a in shared)


async def test_list_pages_with_cursor(client: httpx.AsyncClient) -> None:
    made = {await _agent(client, f"page-{i}") for i in range(5)}
    seen: list[str] = []
    cursor = None
    for _ in range(5):
        params = {"limit": 2, **({"cursor": cursor} if cursor else {})}
        body = (await client.get("/v1/agents", params=params)).json()
        seen += [a["id"] for a in body["data"]]
        cursor = body["next_cursor"]
        if cursor is None:
            break
    assert len(seen) == len(set(seen)) == 5 and set(seen) == made
    r = await client.get("/v1/agents", params={"cursor": "坏的"})
    assert r.status_code == 400 and r.json()["code"] == "INVALID_CURSOR"


async def test_draft_then_publish(client: httpx.AsyncClient) -> None:
    agent_id = await _agent(client, "draft-publish")
    detail = (await client.get(f"/v1/agents/{agent_id}")).json()
    spec = {**detail["spec"], "system_prompt": "改过的提示词"}

    r = await client.put(f"/v1/agents/{agent_id}/draft", json={"spec": spec})
    assert r.status_code == 200, r.text
    detail = (await client.get(f"/v1/agents/{agent_id}")).json()
    assert detail["version"] == 1
    assert detail["has_draft"] and detail["draft_spec"]["system_prompt"] == "改过的提示词"
    assert detail["spec"]["system_prompt"] == "p"

    r = await client.post(f"/v1/agents/{agent_id}/publish", json={"note": "换了提示词"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["version"] == 2 and not body["has_draft"] and body["draft_spec"] is None
    assert body["spec"]["system_prompt"] == "改过的提示词"
    versions = (await client.get(f"/v1/agents/{agent_id}/versions")).json()["data"]
    assert [v["version"] for v in versions] == [2, 1]
    assert versions[0]["note"] == "换了提示词"


async def test_publish_draft_agent_enables_without_new_version(client: httpx.AsyncClient) -> None:
    agent_id = await _agent(client, "draft-agent", enable=False)
    r = await client.post(f"/v1/agents/{agent_id}/publish", json={})
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "enabled" and r.json()["version"] == 1


async def test_the_first_publish_is_version_one(client: httpx.AsyncClient) -> None:
    agent_id = await _agent(client, "first-publish", enable=False)
    url = f"/v1/agents/{agent_id}"
    spec = (await client.get(url)).json()["spec"]
    await client.put(f"{url}/draft", json={"spec": {**spec, "system_prompt": "写好了"}})
    first = (await client.post(f"{url}/publish", json={"note": "第一版"})).json()
    assert (first["status"], first["version"], first["has_draft"]) == ("enabled", 1, False)
    assert first["spec"]["system_prompt"] == "写好了"
    versions = (await client.get(f"{url}/versions")).json()["data"]
    assert [(v["version"], v["note"]) for v in versions] == [(1, "第一版")]
    await client.put(f"{url}/draft", json={"spec": {**spec, "system_prompt": "又改了"}})
    assert (await client.post(f"{url}/publish", json={})).json()["version"] == 2


async def test_a_cli_agent_without_an_image_says_so_when_published(
    client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from atlas_agent.settings import get_settings

    settings = get_settings()
    monkeypatch.setattr(settings, "cli_default_image", "")
    body = {
        "slug": "cli-no-image",
        "name": "编程助手",
        "spec": {
            "kind": "cli",
            "model": {"model": "claude-opus-5"},
            "cli": {"cli_type": "claude-code"},
        },
    }
    made = await client.post("/v1/agents", json=body)
    assert made.status_code == 201, made.text
    url = f"/v1/agents/{made.json()['id']}"
    refused = await client.post(f"{url}/publish", json={})
    assert refused.status_code == 400, refused.text
    assert refused.json()["code"] == "INVALID_SPEC" and "运行镜像" in refused.json()["message"]
    monkeypatch.setattr(settings, "cli_default_image", "atlas-cli-bridge:1")
    ok = await client.post(f"{url}/publish", json={})
    assert ok.status_code == 200, ok.text
    assert ok.json()["version"] == 1 and ok.json()["spec"]["cli"]["image"] == "atlas-cli-bridge:1"


async def test_discard_draft(client: httpx.AsyncClient) -> None:
    agent_id = await _agent(client, "discard-draft")
    spec = (await client.get(f"/v1/agents/{agent_id}")).json()["spec"]
    await client.put(f"/v1/agents/{agent_id}/draft", json={"spec": {**spec, "system_prompt": "x"}})
    assert (await client.delete(f"/v1/agents/{agent_id}/draft")).status_code == 204
    assert (await client.get(f"/v1/agents/{agent_id}")).json()["has_draft"] is False


async def test_two_editors_do_not_overwrite_each_other(client: httpx.AsyncClient) -> None:
    agent_id = await _agent(client, "co-edit")
    other = httpx.AsyncClient(
        transport=client._transport,  # type: ignore[attr-defined]
        base_url="http://test",
        headers={"X-Uid": "00000000-0000-0000-0000-0000000000b2"},
    )
    url = f"/v1/agents/{agent_id}"
    detail = (await client.get(url)).json()
    seen = detail["draft_rev"]
    assert (await other.get(url)).json()["draft_rev"] == seen
    mine = {**detail["spec"], "system_prompt": "我改的"}
    theirs = {**detail["spec"], "system_prompt": "他改的"}

    r = await client.put(f"{url}/draft", json={"spec": mine, "rev": seen})
    assert r.status_code == 200, r.text
    rev = r.json()["rev"]
    assert rev > seen
    r = await other.put(f"{url}/draft", json={"spec": theirs, "rev": seen})
    assert r.status_code == 409, r.text
    err = r.json()
    assert err["code"] == "DRAFT_CONFLICT" and err["details"]["rev"] == rev
    assert err["details"]["by"] in err["message"]
    assert (await other.post(f"{url}/publish", json={"rev": seen})).status_code == 409
    assert (await other.delete(f"{url}/draft", params={"rev": seen})).status_code == 409

    r = await client.post(f"{url}/publish", json={"note": "我的", "rev": rev})
    assert r.status_code == 200, r.text
    assert r.json()["spec"]["system_prompt"] == "我改的"
    latest = (await other.get(url)).json()["draft_rev"]
    r = await other.put(f"{url}/draft", json={"spec": theirs, "rev": latest})
    assert r.status_code == 200, r.text
    assert (await client.put(f"{url}/draft", json={"spec": mine})).status_code == 200
    await other.aclose()


async def test_editor_shows_who_else_is_editing(client: httpx.AsyncClient) -> None:
    agent_id = await _agent(client, "presence")
    bob = "00000000-0000-0000-0000-0000000000b2"
    other = httpx.AsyncClient(
        transport=client._transport,  # type: ignore[attr-defined]
        base_url="http://test",
        headers={"X-Uid": bob},
    )
    url = f"/v1/agents/{agent_id}/editing"
    r = await client.post(url)
    assert r.status_code == 200, r.text
    assert r.json()["editors"] == []
    r = await other.post(url)
    editors = r.json()["editors"]
    assert [e["user_id"] for e in editors] == [AS_USER["X-Uid"]] and editors[0]["seen_s"] <= 1
    assert [e["user_id"] for e in (await client.post(url)).json()["editors"]] == [bob]

    assert (await other.delete(url)).status_code == 204
    assert (await client.post(url)).json()["editors"] == []
    await client.delete(url)
    await other.aclose()


async def test_preview_thread_runs_on_draft_and_stays_out_of_history(
    run_client: httpx.AsyncClient,
) -> None:
    from atlas_agent.db.models import AgentVersion, Run
    from sqlalchemy import select

    client = run_client
    agent_id = await _agent(client, "preview-agent")
    spec = (await client.get(f"/v1/agents/{agent_id}")).json()["spec"]
    await client.put(
        f"/v1/agents/{agent_id}/draft", json={"spec": {**spec, "system_prompt": "草稿"}}
    )

    r = await client.post(f"/v1/agents/{agent_id}/preview-thread")
    assert r.status_code == 201, r.text
    thread_id = r.json()["id"]
    assert r.json()["title"] == "调试预览"
    english = await client.post(
        f"/v1/agents/{agent_id}/preview-thread", headers={"Accept-Language": "en-US"}
    )
    assert english.json()["title"] == "Test preview"
    listed = (await client.get("/v1/threads")).json()["data"]
    assert all(t["id"] != thread_id for t in listed)

    r = await client.post(
        f"/v1/threads/{thread_id}/runs", json={"content": [{"type": "text", "text": "hi"}]}
    )
    assert r.status_code == 202, r.text
    async with get_sessionmaker()() as s:
        run = (
            await s.execute(select(Run).where(Run.run_uuid == UUID(r.json()["run_id"])))
        ).scalar_one()
        version = (
            await s.execute(
                select(AgentVersion).where(
                    AgentVersion.agent_version_uuid == run.agent_version_uuid
                )
            )
        ).scalar_one()
    assert version.kind == "preview" and version.version < 0
    assert version.spec["system_prompt"] == "草稿"
    versions = (await client.get(f"/v1/agents/{agent_id}/versions")).json()["data"]
    assert [v["version"] for v in versions] == [1]


async def test_cli_agent_gets_default_adapter(client: httpx.AsyncClient) -> None:
    r = await client.post(
        "/v1/agents",
        json={
            "slug": "cli-from-template",
            "name": "编程助手",
            "spec": {
                "kind": "cli",
                "model": {"model": "claude-opus-5"},
                "cli": {"cli_type": "claude-code"},
            },
        },
    )
    assert r.status_code == 201, r.text
    assert r.json()["spec"]["cli"]["adapter"] == "node /opt/acp-cli/bin/claude-acp"


async def test_a_dependency_that_is_down_answers_503_not_500() -> None:
    from atlas_agent.providers.llm.model_platform import ModelPlatformUnavailable
    from atlas_base import SYSTEM_BUSY

    app = create_app()

    @app.get("/v1/_down")
    async def down() -> None:
        raise ModelPlatformUnavailable("模型管理平台暂时不可用：ConnectError")

    async with httpx.AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        r = await c.get("/v1/_down")
    assert r.status_code == 503 and r.headers["Retry-After"] == "5"
    assert r.json()["message"] == SYSTEM_BUSY
