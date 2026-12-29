from __future__ import annotations

from typing import Any
from uuid import uuid4

from conftest import ADMIN, OTHER_UID, UID, World


async def _get(world: World, path: str, **params: Any) -> Any:
    r = await world.http.get(f"/v1{path}", headers=world.as_person(ADMIN), params=params)
    assert r.status_code == 200, r.text
    return r.json()


async def _post(world: World, path: str, json: Any = None) -> Any:
    return await world.http.post(f"/v1{path}", headers=world.as_person(ADMIN), json=json)


def _staff(world: World, *uids: str) -> None:
    for n, uid in enumerate(uids):
        phone = f"1380000{n:04}"
        world.phones[uid] = phone
        world.ding.staff[phone] = f"s-{uid[-4:]}"


async def _notify(
    world: World, bot: str, *to: str, id: str = "n1", title: str = "费用偏高"
) -> None:
    body = {"id": id, "bot_id": bot, "to": list(to), "title": title, "text": "超过 8,000 元"}
    r = await world.http.post(
        "/v1/notices", headers=world.as_system(code="alerts"), json={"notices": [body]}
    )
    assert r.status_code == 202, r.text
    await world.settle()


async def _only(world: World, **params: Any) -> dict[str, Any]:
    [row] = (await _get(world, "/records", **params))["items"]
    return row


async def test_only_managers_see_records(world: World) -> None:
    bot = await world.add_bot()
    for path in ("/records", "/options", f"/bots/{bot}", f"/bots/{bot}/matches"):
        r = await world.http.get(f"/v1{path}", headers=world.as_person(UID))
        assert r.status_code == 403, path


async def test_notice_record_shows_who_missed_it_and_why(world: World) -> None:
    bot = await world.add_bot(code="alerts")
    _staff(world, UID)
    world.phones[OTHER_UID] = None
    await _notify(world, bot, UID, OTHER_UID)
    row = await _only(world)
    assert (row["title"], row["status"], row["people"]) == ("费用偏高", "partial", 2)
    assert (row["who"], row["system_name"]) == ("小明", "监控告警")
    d = await _get(world, f"/records/out/{row['id']}")
    assert [(p["name"], p["status"]) for p in d["recipients"]] == [
        ("小明", "sent"),
        ("小红", "failed"),
    ]
    assert "手机号" in d["recipients"][1]["reason"]
    assert d["text"] == "超过 8,000 元" and d["can_resend"]


async def test_resend_reaches_only_those_who_missed_it(world: World) -> None:
    bot = await world.add_bot(code="alerts")
    _staff(world, UID)
    world.phones[OTHER_UID] = None
    await _notify(world, bot, UID, OTHER_UID)
    row = await _only(world)
    _staff(world, UID, OTHER_UID)
    assert (await _post(world, f"/records/out/{row['id']}/resend")).status_code == 204
    await world.settle()
    assert [b["userIds"] for _, b in world.ding.sent] == [
        [f"s-{UID[-4:]}"],
        [f"s-{OTHER_UID[-4:]}"],
    ]
    assert (await _only(world))["status"] == "sent"
    again = await _post(world, f"/records/out/{row['id']}/resend")
    assert again.status_code == 409, "都收到了就没有要重发的"


async def test_nobody_matched_then_resent(world: World) -> None:
    bot = await world.add_bot(code="alerts")
    world.phones[UID] = None
    await _notify(world, bot, UID)
    row = await _only(world, status="unmatched")
    _staff(world, UID)
    assert (await _post(world, f"/records/out/{row['id']}/resend")).status_code == 204
    await world.settle()
    assert (await _only(world))["status"] == "sent"
    assert len(world.rows("msg_send")) == 1


async def test_chat_text_is_never_shown(world: World) -> None:
    bot = await world.add_bot()
    await world.link(bot)
    await world.say(bot, "帮我查工资")
    chat = world.system.bodies()[0]["chat_id"]
    r = await world.http.post(
        "/v1/messages",
        headers=world.as_system(),
        json={"messages": [{"id": "a", "chat_id": chat, "title": "工资明细", "text": "一万元"}]},
    )
    assert r.status_code == 202
    await world.settle()
    rows = (await _get(world, "/records"))["items"]
    assert [r["title"] for r in rows[:2]] == ["文本回复（3 字）", "文本消息（5 字）"]
    assert {r["who"] for r in rows[:2]} == {"小明"}
    assert (rows[0]["status"], rows[1]["status"]) == ("sent", "handed")
    whole = str(rows) + "".join(
        [str(await _get(world, f"/records/{r['direction']}/{r['id']}")) for r in rows]
    )
    assert "工资" not in whole and "一万元" not in whole


async def test_a_message_the_system_does_not_take(world: World) -> None:
    bot = await world.add_bot()
    await world.link(bot)
    world.system.status = 500
    await world.say(bot, "在吗")
    row = await _only(world, status="stuck")
    d = await _get(world, f"/records/in/{row['id']}")
    assert "已尝试 1 次" in d["steps"][-1]["text"] and "将继续重试" in d["steps"][-1]["note"]


async def test_someone_unverified_is_waiting(world: World) -> None:
    bot = await world.add_bot()
    await world.say(bot, "在吗")
    row = await _only(world, status="held")
    assert row["direction"] == "in"
    assert (await _get(world, "/records", status="held", direction="out"))["items"] == []


async def test_pages_follow_each_other_across_both_directions(world: World) -> None:
    bot = await world.add_bot()
    await world.link(bot)
    for n in range(3):
        await world.say(bot, f"第 {n} 句")
    everything = [r["id"] for r in (await _get(world, "/records", size=100))["items"]]
    seen: list[str] = []
    cursor = None
    while True:
        page = await _get(world, "/records", size=2, **({"cursor": cursor} if cursor else {}))
        seen += [r["id"] for r in page["items"]]
        cursor = page["next"]
        if cursor is None:
            break
    assert seen == everything and len(set(seen)) == len(seen)


async def test_search_and_filters(world: World) -> None:
    ours = await world.add_bot()
    alerts = await world.add_bot("demo_other", code="alerts")
    _staff(world, UID)
    await _notify(world, alerts, UID)
    await world.say(ours, "你好")
    assert {r["system_name"] for r in (await _get(world, "/records"))["items"]} == {
        "客户系统",
        "监控告警",
    }
    assert (await _only(world, system="alerts"))["title"] == "费用偏高"
    assert (await _only(world, q="费用"))["title"] == "费用偏高"
    found = (await _get(world, "/records", q="小明"))["items"]
    assert "费用偏高" in {r["title"] for r in found}
    assert (await _only(world, bot=alerts))["title"] == "费用偏高"
    assert (await _get(world, "/records", q="没有这个"))["items"] == []


async def test_records_survive_a_deleted_bot_and_a_quiet_user_center(world: World) -> None:
    bot = await world.add_bot(code="alerts")
    _staff(world, UID)
    await _notify(world, bot, UID)
    await world.http.delete(f"/v1/bots/{bot}", headers=world.as_person(ADMIN))
    world.phones["down"] = None
    row = await _only(world)
    assert row["bot_name"] is None and row["system_name"] == "监控告警"
    assert row["who"] == "未知员工"


async def test_another_company_sees_nothing(world: World) -> None:
    bot = await world.add_elsewhere()
    assert (await _get(world, "/bots"))["total"] == 0
    r = await world.http.get(f"/v1/bots/{bot}", headers=world.as_person(ADMIN))
    assert r.status_code == 404


async def test_bot_detail_and_test_message(world: World) -> None:
    bot = await world.add_bot()
    d = await _get(world, f"/bots/{bot}")
    assert d["created_by"] == "管理员" and d["last_send"] is None
    assert [f["code"] for f in d["channel_form"]["fields"]] == ["client_id", "client_secret"]
    _staff(world, ADMIN)
    r = await _post(world, f"/bots/{bot}/test")
    assert r.status_code == 202, r.text
    await world.settle()
    shown = await _get(world, f"/records/out/{r.json()['record_id']}")
    assert (shown["title"], shown["status"], shown["who"]) == ("测试消息", "sent", "管理员")
    assert (await _get(world, f"/bots/{bot}"))["last_send"]["status"] == "sent"
    assert (await _get(world, "/bots", q="报销", system="crm"))["total"] == 1
    assert (await _get(world, "/bots", system="hr"))["total"] == 0


async def test_manager_replaces_a_credential(world: World) -> None:
    bot = await world.add_bot()
    wrong = {"credential": {"client_id": "demo_app", "client_secret": "sec_wrong"}}
    assert (await _post(world, f"/bots/{bot}/credential", wrong)).status_code == 422
    right = {"credential": {"client_id": "demo_app", "client_secret": world.ding.apps["demo_app"]}}
    assert (await _post(world, f"/bots/{bot}/credential", right)).status_code == 204


async def test_match_board(world: World) -> None:
    bot = await world.add_bot(code="alerts")
    _staff(world, UID)
    world.phones[OTHER_UID] = None
    before = await _get(world, f"/bots/{bot}/matches")
    assert before["total"] == 3 and {r["state"] for r in before["items"]} == {"pending"}
    assert before["items"][0]["phone"] == "138****0000" and before["items"][0]["dept"] == "研发部"
    r = await _post(world, f"/bots/{bot}/matches", {"uids": [UID, OTHER_UID]})
    assert [(m["state"], m["advice"] is None) for m in r.json()] == [
        ("matched", True),
        ("unmatched", False),
    ]
    assert world.ding.sent == [], "只找人，不发消息"
    ok = await _get(world, f"/bots/{bot}/matches", show="matched")
    lost = await _get(world, f"/bots/{bot}/matches", show="unmatched")
    assert [m["uid"] for m in ok["items"]] == [UID] and [m["uid"] for m in lost["items"]] == [
        OTHER_UID
    ]
    assert (await _get(world, f"/bots/{bot}/matches", show="unmatched", q="小明"))["total"] == 0


async def test_a_miss_is_looked_up_again_when_telling(world: World) -> None:
    bot = await world.add_bot(code="alerts")
    world.phones[UID] = None
    await _post(world, f"/bots/{bot}/matches", {"uids": [UID]})
    _staff(world, UID)
    await _notify(world, bot, UID)
    assert (await _only(world))["status"] == "sent"


async def test_verified_people_count_as_matched(world: World) -> None:
    bot = await world.add_bot()
    await world.link(bot)
    found = await _get(world, f"/bots/{bot}/matches", show="matched")
    assert [(m["uid"], m["state"]) for m in found["items"]] == [(UID, "verified")]


async def test_unknown_record(world: World) -> None:
    r = await world.http.get(f"/v1/records/out/{uuid4()}", headers=world.as_person(ADMIN))
    assert r.status_code == 404


async def test_the_page_follows_the_language_of_the_reader(world: World) -> None:
    bot = await world.add_bot(code="alerts")
    world.phones[OTHER_UID] = None
    _staff(world, UID)
    await _notify(world, bot, UID, OTHER_UID)
    row = await _only(world)
    chinese = await _get(world, f"/records/out/{row['id']}")
    world.locales[ADMIN] = "en-US"
    english = await _get(world, f"/records/out/{row['id']}")
    assert [p["reason"] for p in chinese["recipients"]] == [None, "未填写手机号"]
    assert [p["reason"] for p in english["recipients"]] == [None, "No phone number"]
    assert english["system_name"] == "监控告警", "没给英文名就显示中文名"
    assert english["steps"][0]["text"] == "监控告警 submitted a request to send"
    assert "Matched the channel account of 1 person" in [s["text"] for s in english["steps"]]
    options = await _get(world, "/options")
    assert options["channels"][0]["name"] == "DingTalk"
    assert options["systems"][0]["name"] == "CRM"
