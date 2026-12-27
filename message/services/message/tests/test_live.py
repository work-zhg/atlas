from __future__ import annotations

from typing import Any

import httpx
from conftest import ADMIN, World

TEMPLATE = {"card_template": "demo-template.schema"}


async def _chat(world: World, options: dict[str, str] | None = None, **kw: Any) -> str:
    bot = await world.add_bot(options=TEMPLATE if options is None else options)
    await world.link(bot)
    await world.say(bot, "你好", **kw)
    world.ding.sent.clear()
    return world.system.bodies()[-1]["chat_id"]


async def _write(world: World, chat: str, text: str = "", **kw: Any) -> dict[str, Any]:
    r = await world.http.put(
        "/v1/messages/live",
        headers=world.as_system(**kw),
        json={"id": "live-1", "chat_id": chat, "text": text},
    )
    return r.json() if r.status_code == 200 else {"status": r.status_code}


async def _end(world: World, chat: str, text: str = "三天内到账。", **more: Any) -> None:
    said = {"id": "end", "chat_id": chat, "title": "回答", "text": text, "live": "live-1", **more}
    r = await world.http.post("/v1/messages", headers=world.as_system(), json={"messages": [said]})
    assert r.status_code == 202, r.text
    await world.settle()


async def _steps(world: World) -> list[str]:
    head = world.as_person(ADMIN)
    rows = (await world.http.get("/v1/records?direction=out", headers=head)).json()["items"]
    detail = (await world.http.get(f"/v1/records/out/{rows[0]['id']}", headers=head)).json()
    return [s["text"] for s in detail["steps"]]


async def test_card_is_written_and_finished(world: World) -> None:
    chat = await _chat(world)
    assert await _write(world, chat) == {"live": True, "wait_s": 2.0}
    [card] = world.ding.cards.values()
    assert card["state"] == "processing"
    assert card["made"]["cardTemplateId"] == "demo-template.schema"
    assert card["made"]["openSpaceId"] == "dtv1.card//IM_ROBOT.staff1"
    await _write(world, chat, "三天")
    assert (card["state"], card["texts"]) == ("typing", ["三天"])
    await _end(world, chat)
    assert (card["state"], card["texts"][-1]) == ("done", "三天内到账。")
    assert world.ding.sent == []
    assert "已流式输出" in await _steps(world)
    assert await _write(world, chat, "晚到的") == {"live": False, "wait_s": 0.0}


async def test_card_in_a_group(world: World) -> None:
    chat = await _chat(world, group=True, conversation="cid-g")
    await _write(world, chat, "进度")
    [card] = world.ding.cards.values()
    assert card["made"]["openSpaceId"] == "dtv1.card//IM_GROUP.cid-g"
    assert card["made"]["imGroupOpenDeliverModel"] == {"robotCode": "demo_app"}


async def test_off_without_a_template(world: World) -> None:
    chat = await _chat(world, options={})
    assert (await _write(world, chat, "三"))["live"] is False
    await _end(world, chat)
    assert (world.ding.cards, world.ding.texts()) == ({}, ["三天内到账。"])


async def test_refused_card_becomes_a_plain_message(world: World) -> None:
    chat = await _chat(world)
    world.ding.undelivered = "模板不存在"
    assert (await _write(world, chat, "三"))["live"] is False
    await _end(world, chat)
    assert world.ding.texts() == ["三天内到账。"]
    assert "流式输出失败，已改为普通消息" in await _steps(world)


async def test_refused_update_marks_the_card_failed(world: World) -> None:
    chat = await _chat(world)
    await _write(world, chat)
    world.ding.card_answers = [httpx.Response(400, json={"code": "param.error", "message": "变量"})]
    assert (await _write(world, chat, "三"))["live"] is False
    assert [c["state"] for c in world.ding.cards.values()] == ["failed"]
    await _end(world, chat)
    assert world.ding.texts() == ["三天内到账。"]


async def test_throttled_update_slows_down(world: World) -> None:
    chat = await _chat(world)
    await _write(world, chat)
    slow = httpx.Response(
        403, json={"code": "Forbidden.AccessDenied.QpsLimitForApi", "message": "慢点"}
    )
    world.ding.card_answers = [slow]
    assert await _write(world, chat, "三") == {"live": True, "wait_s": 6.0}


async def test_finishing_is_retried_then_sent_plainly(world: World) -> None:
    chat = await _chat(world)
    await _write(world, chat, "三")
    world.ding.card_answers = [httpx.ReadTimeout("没回音"), httpx.Response(503, json={})]
    await _end(world, chat)
    for _ in range(2):
        assert world.ding.sent == []
        await world.due("msg_send")
        await world.settle()
    [card] = world.ding.cards.values()
    assert (card["state"], world.ding.sent) == ("done", [])


async def test_finishing_that_never_works_is_sent_plainly(world: World) -> None:
    chat = await _chat(world)
    await _write(world, chat, "三")
    world.ding.card_answers = [httpx.Response(503, json={}) for _ in range(3)]
    await _end(world, chat)
    for _ in range(2):
        await world.due("msg_send")
        await world.settle()
    assert world.ding.texts() == ["三天内到账。"]
    assert [c["state"] for c in world.ding.cards.values()] == ["failed"]


async def test_long_answer_goes_on_in_plain_messages(world: World) -> None:
    chat = await _chat(world)
    limit = world.ms.settings.dingtalk_text_limit
    text = "\n\n".join(f"{n} " + "字" * (limit - 100) for n in range(3))
    await _write(world, chat, text)
    await _end(world, chat, text)
    [card] = world.ding.cards.values()
    assert card["texts"][-1].startswith("0 ")
    assert [t[0] for t in world.ding.texts()] == ["1", "2"]


async def test_button_is_a_link_inside_the_card(world: World) -> None:
    chat = await _chat(world)
    await _write(world, chat)
    await _end(world, chat, button={"text": "去批准", "url": "https://atlas.example.com/a"})
    [card] = world.ding.cards.values()
    assert card["texts"][-1].endswith("[去批准](https://atlas.example.com/a)")


async def test_others_cannot_write_into_the_chat(world: World) -> None:
    chat = await _chat(world)
    assert await _write(world, chat, code="hr") == {"status": 404}


async def test_options_can_be_changed_without_the_secret(world: World) -> None:
    chat = await _chat(world, options={})
    bot = world.system.bodies()[-1]["bot_id"]
    r = await world.http.put(
        f"/v1/bots/{bot}",
        headers=world.as_person(ADMIN),
        json={"name": "报销助手", "options": {**TEMPLATE, "别的": "x"}},
    )
    assert r.status_code == 200
    r = await world.http.get(f"/v1/bots/{bot}", headers=world.as_person(ADMIN))
    assert r.json()["options"] == TEMPLATE
    assert (await _write(world, chat))["live"] is True
