from __future__ import annotations

import json
from datetime import timedelta
from typing import Any

import httpx
import pytest
from atlas_jobs import NoParams
from atlas_message.outbound.fitting import split_text
from conftest import ADMIN, OTHER_TENANT, World


async def _chat(world: World, **kw: Any) -> tuple[str, str]:
    bot = await world.add_bot()
    await world.link(bot)
    await world.say(bot, "你好", **kw)
    chat = world.system.bodies()[-1]["chat_id"]
    world.ding.sent.clear()
    return bot, chat


async def _send(world: World, chat: str, *ids: str, text: str = "答案", **kw: Any) -> int:
    messages = [{"id": i, "chat_id": chat, "title": "回答", "text": text} for i in ids]
    r = await world.http.post(
        "/v1/messages", headers=world.as_system(**kw), json={"messages": messages}
    )
    await world.settle()
    return r.status_code


async def _status(world: World, *ids: str) -> dict[str, str]:
    r = await world.http.post(
        "/v1/messages/batch", headers=world.as_system(), json={"ids": list(ids)}
    )
    return {m["id"]: m["status"] for m in r.json()}


async def test_send_to_person_and_group(world: World) -> None:
    bot, chat = await _chat(world)
    assert await _send(world, chat, "a") == 202
    path, body = world.ding.sent[0]
    assert path == "/v1.0/robot/oToMessages/batchSend"
    assert (body["robotCode"], body["userIds"]) == ("demo_app", ["staff1"])
    await world.say(bot, "进度", group=True, conversation="cid-g")
    await _send(world, world.system.bodies()[-1]["chat_id"], "b")
    path, body = world.ding.sent[1]
    assert (path, body["openConversationId"]) == ("/v1.0/robot/groupMessages/send", "cid-g")
    assert await _status(world, "a", "b", "没交过") == {"a": "sent", "b": "sent"}


async def test_same_id_is_sent_once(world: World) -> None:
    _, chat = await _chat(world)
    await _send(world, chat, "a", "a")
    await _send(world, chat, "a", "b")
    assert len(world.ding.sent) == 2


async def test_cannot_send_into_chats_of_others(world: World) -> None:
    _, chat = await _chat(world)
    assert await _send(world, chat, "a", code="hr") == 404
    assert await _send(world, chat, "a", tenant=OTHER_TENANT) == 404
    assert world.ding.sent == []


async def test_throttled_is_retried_and_keeps_order(world: World) -> None:
    _, chat = await _chat(world)
    world.ding.answers = [httpx.Response(429, json={"code": "Throttling", "message": "慢点"})]
    await _send(world, chat, "a", text="一")
    await _send(world, chat, "b", text="二")
    assert world.ding.sent == []
    await world.due("msg_send")
    await world.settle()
    assert world.ding.texts() == ["一", "二"]


async def test_no_answer_is_unknown_and_not_resent(world: World) -> None:
    _, chat = await _chat(world)
    world.ding.answers = [httpx.ReadTimeout("没回音")]
    await _send(world, chat, "a", text="一")
    await _send(world, chat, "b", text="二")
    await world.due("msg_send")
    await world.settle()
    assert world.ding.texts() == ["二"]
    assert await _status(world, "a", "b") == {"a": "unknown", "b": "sent"}


async def test_process_died_while_sending_becomes_unknown(world: World) -> None:
    _, chat = await _chat(world)

    async def die(*_: Any) -> None:
        raise RuntimeError("进程停了")

    sending = world.ms.pumps()[2]
    sending._handle = die
    r = await world.http.post(
        "/v1/messages",
        headers=world.as_system(),
        json={"messages": [{"id": "a", "chat_id": chat, "title": "t", "text": "x"}]},
    )
    assert r.status_code == 202
    await sending.round()
    assert await _status(world, "a") == {"a": "sending"}
    await world.shift("msg_send", timedelta(minutes=5), "next_try_at")
    await world.settle()
    await world.ms.cleanup().execute(None, NoParams())  # type: ignore[arg-type]
    assert await _status(world, "a") == {"a": "unknown"}
    assert world.ding.sent == []


async def test_rejected_credential_stops_the_bot(world: World) -> None:
    bot, chat = await _chat(world)
    world.ding.apps["demo_app"] = "demo_changed"
    world.ding.answers = [httpx.Response(401, json={})]
    await _send(world, chat, "a")
    await world.due("msg_send")
    await world.settle()
    assert await _status(world, "a") == {"a": "failed"}
    assert world.rows("msg_bot")[0]["status"] == "invalid"
    [told] = world.system.bodies("bot_state")
    assert (told["bot_id"], told["status"]) == (bot, "invalid")
    r = await world.http.post(
        f"/v1/bots/{bot}/credential",
        headers=world.as_person(ADMIN),
        json={"credential": {"client_id": "demo_app", "client_secret": "demo_changed"}},
    )
    assert r.status_code == 204
    await _send(world, chat, "b")
    assert await _status(world, "b") == {"b": "sent"}


async def test_deleted_bot_leaves_nothing_to_send_with(world: World) -> None:
    bot, chat = await _chat(world)
    r = await world.http.delete(f"/v1/bots/{bot}", headers=world.as_person(ADMIN))
    assert r.status_code == 204
    assert await _send(world, chat, "a") == 404


async def test_long_text_is_split_in_order(world: World) -> None:
    _, chat = await _chat(world)
    limit = world.ms.settings.dingtalk_text_limit
    text = "\n\n".join(f"第{n}段" + "字" * 500 for n in range(12))
    await _send(world, chat, "a", text=text)
    parts = world.ding.texts()
    assert len(parts) > 1
    assert all(len(p) <= limit for p in parts)
    assert "\n\n".join(parts) == text


@pytest.mark.parametrize("limit", [60, 200])
def test_split_keeps_code_fences_closed(limit: int) -> None:
    text = "说明\n\n```\n" + "\n".join(f"line {n}" for n in range(60)) + "\n```\n\n完"
    parts = split_text(text, limit)
    assert all(len(p) <= limit and p.count("```") % 2 == 0 for p in parts)
    joined = "\n".join(parts)
    assert all(f"line {n}" in joined for n in range(60))


async def test_button_makes_an_action_card(world: World) -> None:
    _, chat = await _chat(world)
    button = {"text": "去批准", "url": "https://atlas.example.com/a"}
    said = {"id": "a", "chat_id": chat, "title": "待批准", "text": "申请发消息", "button": button}
    r = await world.http.post("/v1/messages", headers=world.as_system(), json={"messages": [said]})
    assert r.status_code == 202
    await world.settle()
    [(_, body)] = world.ding.sent
    assert body["msgKey"] == "sampleActionCard"
    assert json.loads(body["msgParam"]) == {
        "title": "待批准",
        "text": "### 待批准\n\n申请发消息",
        "singleTitle": "去批准",
        "singleURL": "https://atlas.example.com/a",
    }
