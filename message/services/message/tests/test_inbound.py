from __future__ import annotations

from datetime import timedelta

from atlas_jobs import JobContext, NoParams
from conftest import ADMIN, OTHER_UID, TENANT, UID, World


async def test_unknown_person_is_asked_to_verify_then_message_goes_through(world: World) -> None:
    bot = await world.add_bot()
    await world.say(bot, "报销怎么走")
    await world.say(bot, "在吗")
    assert world.system.got == []
    [hint] = world.ding.texts()
    assert "https://atlas.example.com/message-ui/accounts" in hint

    await world.link(bot)
    assert [b["text"] for b in world.system.bodies()] == ["报销怎么走", "在吗"]
    headers, body = world.system.got[0]
    assert (headers["x-caller-app"], headers["x-tenant-id"]) == ("message", str(TENANT))
    assert headers["x-uid"] == UID
    assert body["from"] == {"uid": UID, "name": "小明"}
    assert (body["bot_id"], body["chat_kind"]) == (bot, "single")
    code = next(r for r in world.rows("msg_inbound") if r["status"] == "ignored")
    assert code["raw"] is None


async def test_the_bot_speaks_the_language_of_the_person(world: World) -> None:
    bot = await world.add_bot()
    world.locales[ADMIN] = "en-US"
    await world.say(bot, "hello")
    assert "获取 6 位验证码" not in world.ding.texts()[-1]
    assert "get a 6-digit code" in world.ding.texts()[-1], "还不认识：用创建机器人的人的语言"
    await world.link(bot)
    assert world.ding.texts()[-1] == "验证通过，以后可以直接和我对话。"
    world.locales[OTHER_UID] = "en-US"
    world.locales[ADMIN] = "zh-CN"
    await world.link(bot, OTHER_UID, staff="staff2", conversation="cid-2")
    assert world.ding.texts()[-1] == "You are verified. You can talk to me directly from now on."


async def test_verified_person_goes_straight_through(world: World) -> None:
    bot = await world.add_bot()
    await world.link(bot)
    await world.say(bot, "123456")
    assert [b["text"] for b in world.system.bodies()] == ["123456"]


async def test_same_message_twice_is_stored_once(world: World) -> None:
    bot = await world.add_bot()
    await world.link(bot)
    assert await world.hear(bot, "你好", msg_id="m1") is True
    assert await world.hear(bot, "你好", msg_id="m1") is False
    await world.settle()
    assert len(world.system.bodies()) == 1


async def test_same_staff_number_in_another_org_is_another_person(world: World) -> None:
    bot = await world.add_bot()
    await world.link(bot)
    await world.say(bot, "冒充", corp="dingcorp2", conversation="cid-2")
    assert world.system.bodies() == []


async def test_code_is_used_once_and_guessing_is_blocked(world: World) -> None:
    bot = await world.add_bot()
    r = await world.http.post("/v1/me/accounts/dingtalk/code", headers=world.as_person())
    code = r.json()["code"]
    wrong = "000000" if code != "000000" else "111111"
    for _ in range(world.ms.settings.code_max_wrong):
        await world.say(bot, wrong)
    assert "不对或已经过期" in world.ding.texts()[-1]
    await world.say(bot, code)
    assert "次数太多" in world.ding.texts()[-1]
    await world.say(bot, code, staff="staff2", conversation="cid-2")
    assert "验证通过" in world.ding.texts()[-1]
    await world.say(bot, code, staff="staff3", conversation="cid-3")
    assert "不对或已经过期" in world.ding.texts()[-1]


async def test_verifying_again_moves_to_the_new_account(world: World) -> None:
    bot = await world.add_bot()
    await world.link(bot)
    await world.link(bot, staff="staff2", conversation="cid-2")
    linked = {r["external_id"]: r["uid"] for r in world.rows("msg_account")}
    assert linked == {"staff1": None, "staff2": UID}


async def test_my_accounts_and_unlink(world: World) -> None:
    bot = await world.add_bot()
    await world.link(bot)
    url = "/v1/me/accounts"
    [mine] = (await world.http.get(url, headers=world.as_person())).json()
    assert (mine["channel"], mine["linked"], mine["display_name"]) == ("dingtalk", True, "小明")
    [other] = (await world.http.get(url, headers=world.as_person(OTHER_UID))).json()
    assert other["linked"] is False
    drop = f"{url}/dingtalk"
    assert (await world.http.delete(drop, headers=world.as_person(OTHER_UID))).status_code == 404
    assert (await world.http.delete(drop, headers=world.as_person())).status_code == 204
    await world.say(bot, "你好")
    assert world.system.bodies() == []


async def test_outsiders_are_refused(world: World) -> None:
    bot = await world.add_bot()
    await world.say(bot, "你好", staff=None)
    assert world.rows("msg_send") == []
    await world.say(bot, "你好", staff=None, group=True, conversation="cid-g")
    assert "企业内部" in world.ding.texts()[0]
    assert world.rows("msg_account") == []


async def test_group_asks_to_verify_in_private_first(world: World) -> None:
    bot = await world.add_bot()
    await world.say(bot, "你好", group=True, conversation="cid-g")
    assert "单独" in world.ding.texts()[0]
    r = await world.http.post("/v1/me/accounts/dingtalk/code", headers=world.as_person())
    await world.say(bot, r.json()["code"], group=True, conversation="cid-g")
    assert [a["uid"] for a in world.rows("msg_account")] == [None]


async def test_group_message_carries_title(world: World) -> None:
    bot = await world.add_bot()
    await world.link(bot)
    await world.say(bot, "进度如何", group=True, conversation="cid-g")
    [body] = world.system.bodies()
    assert (body["chat_kind"], body["chat_title"]) == ("group", "项目群")


async def test_what_cannot_be_read_is_listed(world: World) -> None:
    bot = await world.add_bot()
    await world.link(bot)
    await world.say(bot, "", msgtype="picture", content={"downloadCode": "x"})
    await world.say(bot, "", msgtype="audio", content={"recognition": "帮我请假"})
    first, second = world.system.bodies()
    assert (first["text"], first["skipped"]) == ("", ["picture"])
    assert (second["text"], second["skipped"]) == ("帮我请假", [])


async def test_undelivered_is_retried_in_order_with_the_same_id(world: World) -> None:
    bot = await world.add_bot()
    await world.link(bot)
    world.ding.sent.clear()
    world.system.status = 503
    await world.hear(bot, "一")
    await world.hear(bot, "二")
    await world.settle()
    assert [b["text"] for b in world.system.bodies()] == ["一"]
    world.system.status = 200
    await world.due("msg_delivery")
    await world.settle()
    got = world.system.bodies()
    assert [b["text"] for b in got] == ["一", "一", "二"]
    assert got[0]["id"] == got[1]["id"]
    assert world.ding.texts() == []


async def test_sender_is_told_when_system_stays_down_and_it_ends_after_a_day(world: World) -> None:
    bot = await world.add_bot()
    await world.link(bot)
    world.ding.sent.clear()
    world.system.status = 500
    await world.say(bot, "一")
    for _ in range(2):
        await world.shift("msg_delivery", timedelta(minutes=6), "created_at", "next_try_at")
        await world.due("msg_delivery")
        await world.settle()
    assert world.ding.texts() == ["系统忙，稍后回复你。"]
    await world.shift("msg_delivery", timedelta(hours=24), "created_at")
    await world.due("msg_delivery")
    await world.settle()
    assert world.rows("msg_delivery")[-1]["status"] == "failed"


async def test_cleanup_clears_text_then_rows(world: World) -> None:
    bot = await world.add_bot()
    await world.say(bot, "没验证的")
    ctx: JobContext = None  # type: ignore[assignment]
    await world.shift("msg_inbound", timedelta(hours=25), "created_at")
    await world.ms.cleanup().execute(ctx, NoParams())
    [row] = world.rows("msg_inbound")
    assert (row["status"], row["raw"]) == ("expired", None)
    assert world.rows("msg_send")[0]["body"]
    await world.shift("msg_send", timedelta(days=8), "created_at")
    await world.ms.cleanup().execute(ctx, NoParams())
    assert world.rows("msg_send")[0]["body"] is None
    for table in ("msg_send", "msg_outbound", "msg_inbound"):
        await world.shift(table, timedelta(days=200), "created_at")
    await world.ms.cleanup().execute(ctx, NoParams())
    assert [world.rows(t) for t in ("msg_send", "msg_outbound", "msg_inbound")] == [[], [], []]
