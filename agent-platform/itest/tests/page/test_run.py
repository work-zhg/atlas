from __future__ import annotations

import re

import pytest
from atlas_itest.browser import PageProblems, Screens
from atlas_itest.company import Company
from atlas_itest.config import Config
from atlas_itest.db import Database
from atlas_itest.fakemodel import FakeModel, Usage
from conftest import CHAT_MODEL, Agent
from playwright.sync_api import Page, expect

QUESTION = "你好"
ANSWER = "你好，我是测试助手"
USAGE = Usage(120, 30)


@pytest.mark.case("RUN-P01")
def test_run_p01(
    config: Config,
    company: Company,
    member: str,
    plain_agent: Agent,
    fake_model: FakeModel,
    member_page: Page,
    problems: PageProblems,
    screens: Screens,
    db: Database,
) -> None:
    fake_model.answer(
        ANSWER,
        model=CHAT_MODEL,
        user_message=QUESTION,
        usage=USAGE,
        chars_per_chunk=1,
        ms_per_chunk=300,
    )
    page = member_page
    mine = page.locator("[class*='userMsg']")
    answer = page.locator("[class*='prose']")
    send = page.get_by_role("button", name="发送", exact=True)
    stop = page.get_by_role("button", name="停止", exact=True)

    page.get_by_label("选择智能体").click()
    page.get_by_role("menuitem", name=plain_agent.name).click()
    page.get_by_label("消息输入框").fill(QUESTION)
    screens.take("发送之前")
    send.click()

    page.wait_for_url(re.compile(r"/chat/[0-9a-f-]{36}"))
    thread_id = page.url.rsplit("/", 1)[1]
    expect(mine).to_have_text(QUESTION)
    expect(stop).to_be_visible()
    seen = []
    while stop.is_visible():
        text = "".join(answer.all_inner_texts()).strip()
        if text and text not in seen:
            seen.append(text)
            if len(seen) == 3:
                screens.take("正在回答")
        page.wait_for_timeout(50)
    assert len(seen) >= 5, f"回答不是一段一段出现的，只看到 {seen}"
    assert all(ANSWER.startswith(text) for text in seen), seen

    expect(send).to_be_visible()
    expect(answer).to_have_text(ANSWER)
    recent = page.locator(f"a[href$='/chat/{thread_id}']")
    expect(recent).to_have_count(1)
    expect(recent).to_be_visible()
    screens.take("回答写完")

    page.reload()
    expect(mine).to_have_text(QUESTION)
    expect(answer).to_have_text(ANSWER)
    expect(recent).to_be_visible()
    screens.take("刷新以后")

    api = f"{config.base_url}/atlas/v1"
    newest_first = page.request.get(f"{api}/threads/{thread_id}/messages").json()["data"]
    messages = newest_first[::-1]
    assert [(m["role"], _text(m)) for m in messages] == [
        ("user", QUESTION),
        ("assistant", ANSWER),
    ]
    run_id = messages[1]["run_id"]
    run = page.request.get(f"{api}/runs/{run_id}").json()
    assert (run["status"], run["input_tokens"], run["output_tokens"]) == (
        "succeeded",
        USAGE.input_tokens,
        USAGE.output_tokens,
    )

    requests = fake_model.requests(CHAT_MODEL)
    assert len(requests) == 1
    last = [m for m in requests[0]["body"]["messages"] if m["role"] == "user"][-1]
    assert last["content"] == QUESTION

    _check_database(db, thread_id, run_id, company.people[member].id)
    assert problems.found == []


def _text(message: dict) -> str:
    return "".join(b["text"] for b in message["content"] if b["type"] == "text")


def _check_database(db: Database, thread_id: str, run_id: str, owner: str) -> None:
    threads = db.rows(
        "atlas",
        "SELECT status, message_count, created_by_uuid::text AS created_by"
        " FROM thread WHERE thread_uuid = %(id)s",
        id=thread_id,
    )
    assert threads == [{"status": "active", "message_count": 2, "created_by": owner}]

    messages = db.rows(
        "atlas", "SELECT role FROM message WHERE thread_uuid = %(id)s ORDER BY id", id=thread_id
    )
    assert [m["role"] for m in messages] == ["user", "assistant"]

    runs = db.rows(
        "atlas",
        "SELECT run_uuid::text AS id, status, input_tokens, output_tokens, step_count, last_seq,"
        " finished_at IS NOT NULL AS finished FROM run WHERE thread_uuid = %(id)s",
        id=thread_id,
    )
    last_seq = runs[0].pop("last_seq")
    assert runs == [
        {
            "id": run_id,
            "status": "succeeded",
            "input_tokens": USAGE.input_tokens,
            "output_tokens": USAGE.output_tokens,
            "step_count": 1,
            "finished": True,
        }
    ]

    events = db.rows(
        "atlas", "SELECT seq, type FROM run_event WHERE run_uuid = %(id)s ORDER BY id", id=run_id
    )
    seqs = [e["seq"] for e in events]
    assert seqs[0] == 1
    assert seqs[-1] == last_seq
    assert seqs == sorted(set(seqs))
    assert (events[0]["type"], events[-1]["type"]) == ("run.started", "run.finished")

    calls = db.rows(
        "atlas_modelgateway",
        "SELECT status, input_tokens, output_tokens FROM gw_model_call"
        " WHERE session_key = %(id)s AND model = %(model)s",
        id=thread_id,
        model=CHAT_MODEL,
    )
    assert calls == [
        {
            "status": "ok",
            "input_tokens": USAGE.input_tokens,
            "output_tokens": USAGE.output_tokens,
        }
    ]
