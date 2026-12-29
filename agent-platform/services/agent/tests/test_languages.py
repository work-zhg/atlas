from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import aclosing
from typing import Any

import httpx
import mock_pg
import pytest
from atlas_agent.api.app import create_app
from atlas_agent.db.models import AppUser, Run, RunEvent
from atlas_agent.db.session import get_sessionmaker
from atlas_agent.executor.compose import build_executor
from atlas_agent.settings import get_settings
from atlas_base import Text
from httpx import ASGITransport
from langchain_core.messages import AIMessageChunk

from tests.fake_uc import AS_USER, FakeUC
from tests.fakes import TurnModel
from tests.test_runs_api import setup_thread, wait_for_status

ENGLISH = {"Accept-Language": "en-US"}
CHINESE = {"Accept-Language": "zh-CN"}


class Broken(TurnModel):
    async def _astream(self, *_: Any, **__: Any) -> AsyncIterator[Any]:
        raise RuntimeError("内部细节")
        yield


async def _start(model: TurnModel, headers: dict[str, str]) -> tuple[httpx.AsyncClient, str, str]:
    app = create_app()
    app.state.executor = build_executor(
        get_sessionmaker(), get_settings(), model_builder=lambda *_a, **_k: model
    )
    http = httpx.AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test", headers=AS_USER
    )
    thread = await setup_thread(http)
    started = await http.post(
        f"/v1/threads/{thread}/runs",
        json={"content": [{"type": "text", "text": "hi"}]},
        headers=headers,
    )
    assert started.status_code == 202, started.text
    run = started.json()["run_id"]
    await wait_for_status(http, run)
    return http, thread, run


@pytest.mark.parametrize(
    ("headers", "locale", "language"),
    [(ENGLISH, "en-US", "English"), (CHINESE, "zh-CN", "简体中文"), ({}, "zh-CN", "简体中文")],
)
async def test_a_run_keeps_the_language_it_was_started_in(
    headers: dict[str, str], locale: str, language: str
) -> None:
    model = TurnModel(scripts=[[AIMessageChunk(content="ok")]])
    http, _, _ = await _start(model, headers)
    async with aclosing(http):
        [row] = mock_pg.rows(Run)
        assert row["locale"] == locale
        assert language in str(model.seen[0][0].content)


async def test_a_failure_is_told_in_the_language_of_the_reader() -> None:
    http, _, run = await _start(Broken(scripts=[]), ENGLISH)
    async with aclosing(http):
        chinese = (await http.get(f"/v1/runs/{run}", headers=CHINESE)).json()
        english = (await http.get(f"/v1/runs/{run}", headers=ENGLISH)).json()
    assert chinese["status"] == english["status"] == "failed"
    assert not chinese["error_message"].isascii()
    assert english["error_message"].replace("’", "'").isascii()
    [row] = mock_pg.rows(Run)
    assert row["error_message"] == chinese["error_message"]
    assert row["error_message_text"] is not None
    failed = [e for e in mock_pg.rows(RunEvent) if e["type"] == "run.failed"]
    assert failed and all(isinstance(e["data"]["message"], Text) for e in failed)


async def test_the_language_and_timezone_of_a_person_are_kept(fake_user_center: FakeUC) -> None:
    uid = fake_user_center.add("emma", ["agent:use"])
    fake_user_center.users["emma"].update(locale="en-US", timezone="Europe/London")
    async with httpx.AsyncClient(
        transport=ASGITransport(app=create_app()), base_url="http://test", headers={"X-Uid": uid}
    ) as http:
        assert (await http.get("/v1/me")).status_code == 200
    [me] = [u for u in mock_pg.rows(AppUser) if str(u["user_uuid"]) == uid]
    assert (me["locale"], me["timezone"]) == ("en-US", "Europe/London")


async def test_answers_of_the_interface_follow_the_reader() -> None:
    http, _, _ = await _start(TurnModel(scripts=[[AIMessageChunk(content="ok")]]), CHINESE)
    async with aclosing(http):
        chinese = (await http.get("/v1/tools", headers=CHINESE)).json()
        english = (await http.get("/v1/tools", headers=ENGLISH)).json()
        assert [x["name"] for x in chinese["data"]] == [x["name"] for x in english["data"]]
        assert chinese != english
        missing = await http.get("/v1/runs/00000000-0000-0000-0000-000000000009", headers=ENGLISH)
        assert missing.status_code == 404 and missing.json()["message"].isascii()
