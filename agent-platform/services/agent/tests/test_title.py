from __future__ import annotations

from uuid import UUID

import httpx
import pytest
from atlas_agent.api.app import create_app
from atlas_agent.db.session import get_sessionmaker
from atlas_agent.executor.compose import build_executor
from atlas_agent.services.title import _clean, fallback_title
from atlas_agent.settings import get_settings
from atlas_engine.contracts.spec import ModelSpec
from httpx import ASGITransport

from tests.fake_uc import AS_USER
from tests.fakes import bind_service_model, raising_model, text_model
from tests.test_runs_api import wait_for_status


def make_app(reply: str = "生成的标题"):
    app = create_app()
    app.state.executor = build_executor(
        get_sessionmaker(),
        get_settings(),
        model_builder=lambda *_a, **_k: text_model(reply),
    )
    return app


@pytest.fixture
async def client() -> httpx.AsyncClient:
    transport = ASGITransport(app=make_app())
    async with httpx.AsyncClient(transport=transport, base_url="http://test", headers=AS_USER) as c:
        yield c


async def _thread(client: httpx.AsyncClient, *, title: str = "") -> str:
    agent = await client.post(
        "/v1/agents",
        json={
            "slug": "titler-test",
            "name": "标题测试",
            "spec": {"system_prompt": "p", "model": {"model": "claude-opus-5"}},
        },
    )
    assert agent.status_code == 201, agent.text
    thread = await client.post("/v1/threads", json={"agent_id": agent.json()["id"], "title": title})
    return thread.json()["id"]


async def _run_once(client: httpx.AsyncClient, thread_id: str) -> None:
    res = await client.post(
        f"/v1/threads/{thread_id}/runs",
        json={"content": [{"type": "text", "text": "介绍一下 Atlas 的分层设计"}]},
    )
    assert res.status_code == 202, res.text
    await wait_for_status(client, res.json()["run_id"])


async def test_new_thread_gets_generated_title(client: httpx.AsyncClient) -> None:
    await bind_service_model("title", "claude-haiku-4-5")
    thread_id = await _thread(client)
    before = (await client.get(f"/v1/threads/{thread_id}")).json()
    assert before["title_source"] == "pending"

    await _run_once(client, thread_id)

    after = (await client.get(f"/v1/threads/{thread_id}")).json()
    assert after["title"] == "生成的标题"
    assert after["title_source"] == "generated"


async def test_manual_title_is_never_overwritten(client: httpx.AsyncClient) -> None:
    thread_id = await _thread(client, title="我自己起的名字")
    created = (await client.get(f"/v1/threads/{thread_id}")).json()
    assert created["title_source"] == "manual"

    await _run_once(client, thread_id)

    after = (await client.get(f"/v1/threads/{thread_id}")).json()
    assert after["title"] == "我自己起的名字"
    assert after["title_source"] == "manual"


async def test_title_generated_only_once(client: httpx.AsyncClient) -> None:
    thread_id = await _thread(client)
    await _run_once(client, thread_id)
    first = (await client.get(f"/v1/threads/{thread_id}")).json()["title"]

    await _run_once(client, thread_id)
    second = (await client.get(f"/v1/threads/{thread_id}")).json()["title"]

    assert first == second


async def test_failed_turn_leaves_a_placeholder_title() -> None:
    boom = type("Boom", (Exception,), {})("上游挂了")
    boom.status_code = 500  # type: ignore[attr-defined]
    down = True

    def build(spec: ModelSpec, *_a: object, **_k: object) -> object:
        answers = raising_model(boom) if down else text_model("答完了")
        return answers if spec.model == "claude-opus-5" else text_model("生成的标题")

    app = create_app()
    app.state.executor = build_executor(get_sessionmaker(), get_settings(), model_builder=build)
    async with httpx.AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test", headers=AS_USER
    ) as client:
        await bind_service_model("title", "claude-haiku-4-5")
        thread_id = await _thread(client)
        await _run_once(client, thread_id)
        failed = (await client.get(f"/v1/threads/{thread_id}")).json()
        assert failed["title"] == fallback_title("介绍一下 Atlas 的分层设计")
        assert failed["title_source"] == "pending"

        down = False
        await _run_once(client, thread_id)
        after = (await client.get(f"/v1/threads/{thread_id}")).json()
        assert (after["title"], after["title_source"]) == ("生成的标题", "generated")


class IdleExecutor:
    async def dispatch(self, run_id: UUID) -> None:
        return None


@pytest.mark.parametrize("kind", ["native", "cli"])
async def test_the_question_is_the_title_until_the_turn_ends(kind: str) -> None:
    app = create_app()
    app.state.executor = IdleExecutor()
    spec = {"model": {"model": "claude-opus-5"}}
    spec |= {"system_prompt": "p"} if kind == "native" else {"cli": {"cli_type": "claude-code"}}
    async with httpx.AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test", headers=AS_USER
    ) as client:
        r = await client.post(
            "/v1/agents", json={"slug": "waits", "name": "等批准", "spec": {"kind": kind, **spec}}
        )
        assert r.status_code == 201, r.text
        r = await client.post("/v1/threads", json={"agent_id": r.json()["id"]})
        thread_id = r.json()["id"]
        r = await client.post(
            f"/v1/threads/{thread_id}/runs",
            json={"content": [{"type": "text", "text": "删掉临时文件"}]},
        )
        assert r.status_code == 202, r.text
        thread = (await client.get(f"/v1/threads/{thread_id}")).json()
    assert (thread["title"], thread["title_source"]) == ("删掉临时文件", "pending")


def test_clean_strips_quotes_and_trailing_punctuation() -> None:
    assert _clean('  "Atlas 分层设计"  ') == "Atlas 分层设计"
    assert _clean("Atlas 分层设计。") == "Atlas 分层设计"
    assert _clean("「Atlas 分层设计」") == "Atlas 分层设计"


def test_clean_caps_at_twenty_cjk_widths() -> None:
    assert len(_clean("一" * 50)) == 20

    real = "Python GIL全局解释器锁原理与限制"
    assert _clean(real) == real

    latin = "a" * 40
    assert _clean(latin) == latin
    assert _clean("a" * 41) == "a" * 40


def test_fallback_truncates_first_message() -> None:
    assert fallback_title("一" * 100) == "一" * 24
    assert fallback_title("") == "新对话"
    assert fallback_title("介绍一下\n\n  Atlas") == "介绍一下 Atlas"
