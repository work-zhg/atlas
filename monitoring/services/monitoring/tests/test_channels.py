from __future__ import annotations

import smtplib
from email.message import EmailMessage
from typing import Any

import pytest
from kit import City, rule, when


async def test_life_of_a_channel(city: City) -> None:
    lin, zhou = city.lin(), city.lin("周也")
    group = await lin.channel("费用群")
    person = await lin.channel("只发给我", lin.uid, zhou.uid)
    (one, two) = (await lin("GET", "/channels"))["data"]
    assert (one["name"], one["bot"]["name"], one["rules"], one["usable"]) == (
        "费用群",
        "费用群",
        0,
        True,
    )
    assert [p["name"] for p in two["people"]] == ["林溪", "周也"]
    await lin.save(rule(when("cost > 50", group, person)))
    assert [c["rules"] for c in (await lin("GET", "/channels"))["data"]] == [1, 1]
    await city.notify()
    assert sorted(len(n["to"]) for n in lin.told()) == [0, 2]

    assert (await lin("POST", f"/channels/{group}/test"))["error"] is None
    city.around.failing["费用群"] = "机器人已被移出群"
    assert (await lin("POST", f"/channels/{group}/test"))["error"] == "机器人已被移出群"
    bot = {"name": "费用群", "kind": "bot", "bot_uuid": one["bot"]["uuid"]}
    taken = await lin("PUT", f"/channels/{person}", bot, status=422)
    assert taken["code"] == "CHANNEL_INVALID"
    await lin("PUT", f"/channels/{group}", {**bot, "name": "只发给我"}, status=409)
    await lin("DELETE", f"/channels/{group}")
    await lin("DELETE", f"/channels/{person}")
    (row,) = (await lin("GET", "/rules"))["data"]
    assert (row["channels"], row["unreachable"]) == ([], True)


async def test_what_a_channel_needs(city: City) -> None:
    lin = city.lin()
    bot = lin.company.bot("group", "群")
    body = {"name": "群", "kind": "bot", "bot_uuid": bot}

    async def why(**changes: Any) -> str:
        return str((await lin("POST", "/channels", {**body, **changes}, status=422))["message"])

    assert await why(name=" ") == "请输入名称"
    assert await why(bot_uuid=None) == "请选择机器人"
    app = lin.company.bot("app", "助手")
    assert await why(kind="person", bot_uuid=app) == "请选择接收人"
    assert await why(kind="mail", bot_uuid=None, addresses=["a@b.cn"]) == "邮件渠道仅平台企业可用"
    assert await why(locale="fr") == "不支持的语言：fr"
    lin.company.bots[bot]["status"] = "disabled"
    gone = await lin("POST", "/channels", body, status=409)
    assert gone["message"] == "机器人不可用，请重新选择"
    city.m.settings.biz_max_channels = 0
    lin.company.bots[bot]["status"] = "ready"
    full = await lin("POST", "/channels", body, status=409)
    assert full["message"] == "通知渠道已达上限 0 个"


class Mail:
    def __init__(self) -> None:
        self.sent: list[EmailMessage] = []
        self.refused: dict[str, Any] = {}

    def __call__(self, *_: Any, **__: Any) -> Mail:
        return self

    def __enter__(self) -> Mail:
        return self

    def __exit__(self, *_: Any) -> None: ...

    def send_message(self, mail: EmailMessage) -> dict[str, Any]:
        self.sent.append(mail)
        return self.refused


async def test_mail_and_the_ops_group(city: City, monkeypatch: pytest.MonkeyPatch) -> None:
    chen = city.chen()
    await city.adopt()
    listed = (await chen("GET", "/channels"))["data"]
    (ops,) = listed
    assert (ops["name"], ops["fixed"], ops["rules"]) == ("平台运维群", True, 13)
    refused = await chen("DELETE", f"/channels/{ops['channel_uuid']}", status=409)
    assert refused["code"] == "CHANNEL_FIXED"
    assert (await chen("POST", f"/channels/{ops['channel_uuid']}/test"))["error"] is None
    assert city.around.ops_group[-1].startswith("【测试】通知渠道")
    city.around.ops_group_down = True
    said = (await chen("POST", f"/channels/{ops['channel_uuid']}/test"))["error"]
    assert said == "对方拒绝：sign match fail（19021）"

    body = {"name": "值班邮箱", "kind": "mail", "addresses": ["oncall@example.com"]}
    bad = {**body, "addresses": ["oncall"]}
    assert "格式错误" in (await chen("POST", "/channels", bad, status=422))["message"]
    mail = (await chen("POST", "/channels", body))["channel_uuid"]
    assert "未配置邮件服务器" in (await chen("POST", f"/channels/{mail}/test"))["error"]
    server = Mail()
    monkeypatch.setattr(smtplib, "SMTP_SSL", server)
    city.m.settings.smtp_host, city.m.settings.smtp_sender = "smtp.invalid", "a@example.com"
    assert (await chen("POST", f"/channels/{mail}/test"))["error"] is None
    assert server.sent[0]["Subject"] == "【测试】通知渠道"


async def test_choices_for_bots_and_people(city: City) -> None:
    lin = city.lin()
    lin.company.bot("group", "费用群")
    lin.company.bot("app", "助手")
    bots = await lin("GET", "/bots", kind="bot")
    assert [b["name"] for b in bots["data"]] == ["费用群"]
    people = await lin("GET", "/people", q="林")
    assert [p["name"] for p in people["data"]] == ["林溪"]
