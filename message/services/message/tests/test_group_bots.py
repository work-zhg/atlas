from __future__ import annotations

import json
from typing import Any
from urllib.parse import parse_qs

import httpx
import pytest
from conftest import ADMIN, UID, World

DING = "https://oapi.dingtalk.com/robot/send?access_token=demo_x"
WECOM = "https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=demo_x"
FEISHU = "https://open.feishu.cn/open-apis/bot/v2/hook/demo_x"
BUTTON = {"text": "查看", "url": "https://atlas.example.com/ops/alerts"}


async def _add(world: World, channel: str = "dingtalk_group", url: str = DING, **more: str) -> str:
    r = await world.create_bot(channel, {"url": url, **more}, code="alerts")
    assert r.status_code == 201, r.text
    return r.json()["id"]


async def _notify(world: World, bot: str, *to: str, **kw: Any) -> httpx.Response:
    body = {"id": "n1", "bot_id": bot, "to": list(to), "title": "【严重】费用", "text": "超了"}
    r = await world.http.post(
        "/v1/notices", headers=world.as_system(code="alerts"), json={"notices": [body | kw]}
    )
    await world.settle()
    return r


async def _result(world: World) -> dict[str, Any]:
    r = await world.http.post(
        "/v1/notices/batch", headers=world.as_system(code="alerts"), json={"ids": ["n1"]}
    )
    [found] = r.json()
    return found


@pytest.mark.parametrize(
    ("channel", "url"),
    [
        ("dingtalk_group", "http://oapi.dingtalk.com/robot/send"),
        ("dingtalk_group", "https://oapi.dingtalk.com.evil.example/x"),
        ("dingtalk_group", "https://user@oapi.dingtalk.com/x"),
        ("dingtalk_group", "https://oapi.dingtalk.com:8443/x"),
        ("dingtalk_group", "https://oapi.dingtalk.com:x/x"),
        ("dingtalk_group", WECOM),
        ("wecom_group", "https://10.0.0.1/x"),
    ],
)
async def test_only_the_channels_own_address(world: World, channel: str, url: str) -> None:
    r = await world.create_bot(channel, {"url": url})
    assert (r.status_code, r.json()["code"]) == (422, "CREDENTIAL_REJECTED")


async def test_a_signed_card_reaches_the_group(world: World) -> None:
    bot = await _add(world, secret="demo_sign")
    assert (await _notify(world, bot, button=BUTTON)).status_code == 202
    [request] = world.group.got
    query = parse_qs(request.url.query.decode())
    assert query["access_token"] == ["demo_x"]
    assert query["sign"] and query["timestamp"]
    card = json.loads(request.content)["actionCard"]
    assert card["text"] == "### 【严重】费用\n\n超了"
    assert card["singleURL"] == BUTTON["url"]
    assert await _result(world) == {"id": "n1", "status": "sent", "reason": None, "people": []}
    assert "demo_x" not in str(world.rows("msg_bot"))


async def test_each_channel_has_its_own_shape(world: World) -> None:
    await _notify(world, await _add(world, "wecom_group", WECOM), button=BUTTON)
    await _notify(world, await _add(world, "feishu_group", FEISHU, secret="demo_s"), id="n2")
    wecom, feishu = (json.loads(r.content) for r in world.group.got)
    assert wecom["markdown"]["content"].endswith(f"[查看]({BUTTON['url']})")
    assert feishu["card"]["header"]["title"]["content"] == "【严重】费用"
    assert feishu["sign"] and feishu["timestamp"]


async def test_refusals_are_told_and_can_be_sent_again(world: World) -> None:
    bot = await _add(world)
    world.group.reply = httpx.Response(200, json={"errcode": 310000, "errmsg": "sign not match"})
    await _notify(world, bot)
    found = await _result(world)
    assert (found["status"], found["reason"]) == ("failed", "渠道拒绝：sign not match（310000）")
    admin = world.as_person(ADMIN)
    [row] = (await world.http.get("/v1/records", headers=admin)).json()["items"]
    assert (row["who"], row["status"]) == ("机器人所在的群", "failed")
    world.group.reply = httpx.Response(200, json={"errcode": 0})
    r = await world.http.post(f"/v1/records/out/{row['id']}/resend", headers=admin)
    assert r.status_code == 204, r.text
    await world.settle()
    assert (await _result(world))["status"] == "sent"


async def test_too_fast_is_tried_later(world: World) -> None:
    bot = await _add(world)
    world.group.reply = httpx.Response(200, json={"errcode": 130101, "errmsg": "too fast"})
    await _notify(world, bot)
    assert (await _result(world))["status"] == "queued"


async def test_group_takes_no_people_and_others_need_them(world: World) -> None:
    group, app = await _add(world), await world.add_bot(code="alerts")
    for r in (await _notify(world, group, UID), await _notify(world, app)):
        assert (r.status_code, r.json()["code"]) == (422, "NOTICE_TARGET_WRONG")


async def test_no_connection_is_kept_and_address_can_change(world: World) -> None:
    bot = await _add(world)
    assert await world.ms.keeper()._wanted() == set()
    admin = world.as_person(ADMIN)
    d = (await world.http.get(f"/v1/bots/{bot}", headers=admin)).json()
    assert (d["kind"], d["connected"]) == ("group", True)
    new = {"credential": {"url": DING.replace("demo_x", "demo_y")}}
    r = await world.http.post(f"/v1/bots/{bot}/credential", headers=admin, json=new)
    assert r.status_code == 204
    r = await world.http.post(f"/v1/bots/{bot}/test", headers=admin)
    assert r.status_code == 202
    await world.settle()
    assert "demo_y" in str(world.group.got[0].url)
