from __future__ import annotations

from datetime import timedelta
from typing import Any
from uuid import UUID

import httpx
from conftest import ADMIN, OTHER_TENANT, OTHER_UID, UID, World


def _person(n: int) -> str:
    return str(UUID(int=0xB000 + n))


def _staff(world: World, *uids: str) -> None:
    for n, uid in enumerate(uids):
        phone = f"1380000{n:04}"
        world.phones[uid] = phone
        world.ding.staff[phone] = f"s-{uid[-4:]}"


async def _notify(
    world: World, bot: str, *to: str, id: str = "n1", text: str = "费用超了", **kw: Any
) -> int:
    body = {"id": id, "bot_id": bot, "to": list(to), "title": "告警", "text": text}
    r = await world.http.post(
        "/v1/notices", headers=world.as_system(code="alerts", **kw), json={"notices": [body]}
    )
    await world.settle()
    return r.status_code


async def _people(world: World, id: str = "n1") -> dict[str, tuple[str, str | None]]:
    r = await world.http.post(
        "/v1/notices/batch", headers=world.as_system(code="alerts"), json={"ids": [id]}
    )
    [found] = r.json()
    return {p["uid"]: (p["status"], p["reason"]) for p in found["people"]}


async def test_people_are_found_by_phone_and_told_together(world: World) -> None:
    bot = await world.add_bot(code="alerts")
    _staff(world, UID, OTHER_UID)
    assert await _notify(world, bot, UID, OTHER_UID, UID) == 202
    [(path, body)] = world.ding.sent
    assert path == "/v1.0/robot/oToMessages/batchSend"
    assert sorted(body["userIds"]) == sorted([f"s-{UID[-4:]}", f"s-{OTHER_UID[-4:]}"])
    assert await _people(world) == {UID: ("sent", None), OTHER_UID: ("sent", None)}
    await _notify(world, bot, UID, OTHER_UID)
    assert len(world.ding.sent) == 1, "同一个编号只发一次"
    await _notify(world, bot, UID, id="n2")
    assert len(world.ding.asked) == 2, "找到过的不再查"


async def test_twenty_at_a_time(world: World) -> None:
    bot = await world.add_bot(code="alerts")
    people = [_person(n) for n in range(45)]
    _staff(world, *people)
    await _notify(world, bot, *people)
    assert sorted(len(b["userIds"]) for _, b in world.ding.sent) == [5, 20, 20]
    assert {s for s, _ in (await _people(world)).values()} == {"sent"}


async def test_each_person_has_their_own_reason(world: World) -> None:
    bot = await world.add_bot(code="alerts")
    gone, blank, stranger, left = (_person(n) for n in range(4))
    _staff(world, UID, left)
    world.phones |= {blank: None, stranger: "13899999999"}
    world.ding.invalid = {f"s-{left[-4:]}"}
    await _notify(world, bot, UID, gone, blank, stranger, left)
    found = await _people(world)
    assert found.pop(UID) == ("sent", None)
    assert {s for s, _ in found.values()} == {"failed"}
    assert "停用" in (found[gone][1] or "")
    assert "没有填手机号" in (found[blank][1] or "")
    assert "没有用这个手机号的员工" in (found[stranger][1] or "")
    assert "找不到这个人" in (found[left][1] or "")
    assert left not in {m["uid"] for m in world.rows("msg_match")}, "下次重新找"


async def test_missing_permission_says_what_to_open(world: World) -> None:
    bot = await world.add_bot(code="alerts")
    _staff(world, UID)
    world.ding.lookup = {"errcode": 88, "sub_msg": "应用尚未开通所需的权限"}
    await _notify(world, bot, UID)
    status, reason = (await _people(world))[UID]
    assert status == "failed"
    assert "应用尚未开通所需的权限（88）" in (reason or "")


async def test_a_match_does_not_let_anyone_talk(world: World) -> None:
    bot = await world.add_bot()
    _staff(world, UID)
    r = await world.http.post(
        "/v1/notices",
        headers=world.as_system(),
        json={"notices": [{"id": "n1", "bot_id": bot, "to": [UID], "title": "t", "text": "x"}]},
    )
    assert r.status_code == 202
    await world.settle()
    assert [m["external_id"] for m in world.rows("msg_match")] == [f"s-{UID[-4:]}"]
    await world.say(bot, "查一下工资", staff=f"s-{UID[-4:]}")
    assert world.system.bodies() == []
    assert "需要验证身份" in world.ding.texts()[-1]


async def test_verified_account_is_used_without_a_lookup(world: World) -> None:
    bot = await world.add_bot(code="alerts")
    await world.link(bot)
    world.ding.sent.clear()
    world.phones[UID] = None
    await _notify(world, bot, UID)
    assert world.ding.sent[0][1]["userIds"] == ["staff1"]
    assert world.ding.asked == []


async def test_known_people_are_told_while_the_rest_wait(world: World) -> None:
    bot = await world.add_bot(code="alerts")
    _staff(world, UID, OTHER_UID)
    await _notify(world, bot, UID)
    await world.shift("msg_match", timedelta(days=2), "created_at")
    world.phones["down"] = None
    await _notify(world, bot, UID, OTHER_UID, id="n2")
    assert len(world.ding.sent) == 2, "用户中心停着，上次找到的先发"
    found = await _people(world, "n2")
    assert (found[UID][0], found[OTHER_UID][0]) == ("sent", "queued")
    del world.phones["down"]
    await world.due("msg_send")
    await world.settle()
    assert world.ding.sent[-1][1]["userIds"] == [f"s-{OTHER_UID[-4:]}"]
    assert {s for s, _ in (await _people(world, "n2")).values()} == {"sent"}


async def test_lookup_that_cannot_connect_is_retried(world: World) -> None:
    bot = await world.add_bot(code="alerts")
    _staff(world, UID, OTHER_UID)
    world.ding.lookup = httpx.ConnectError("连不上")
    await _notify(world, bot, UID, OTHER_UID)
    assert len(world.ding.asked) == 1, "连不上就不接着查了"
    assert (await _people(world))[UID][0] == "queued"
    world.ding.lookup = None
    await world.due("msg_send")
    await world.settle()
    assert {s for s, _ in (await _people(world)).values()} == {"sent"}


async def test_only_with_own_bots(world: World) -> None:
    bot = await world.add_bot()
    _staff(world, ADMIN)
    assert await _notify(world, bot, ADMIN) == 404
    mine = await world.add_bot("demo_other", code="alerts")
    assert await _notify(world, mine, ADMIN, tenant=OTHER_TENANT) == 404
    assert world.ding.sent == []


async def test_a_system_that_only_notifies(world: World) -> None:
    bot = await world.add_bot(code="alerts")
    await world.say(bot, "怎么处理")
    assert world.ding.texts() == ["这个机器人只发通知，不能对话。"]
    assert world.rows("msg_delivery") == []


async def test_deleted_bot_ends_what_was_waiting(world: World) -> None:
    bot = await world.add_bot(code="alerts")
    _staff(world, UID)
    world.ding.lookup = httpx.ConnectError("连不上")
    await _notify(world, bot, UID)
    r = await world.http.delete(f"/v1/bots/{bot}", headers=world.as_system(code="alerts"))
    assert r.status_code == 204
    await world.due("msg_send")
    await world.settle()
    assert (await _people(world))[UID] == ("failed", "机器人已经删除")
