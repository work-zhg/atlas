from __future__ import annotations

import json
from collections.abc import AsyncIterator
from typing import Any

import httpx
import pytest
from atlas_monitoring.api.app import create_app
from atlas_opsapi import OperatorStamp, sign
from conftest import ALERT_TOKEN, OPS_KEY
from fakes import World, definition, route

A = {"tenant_name": "企业甲", "model": "模型 A"}


class Ops:
    def __init__(self, http: httpx.AsyncClient) -> None:
        self.http = http
        self.locale = "zh-CN"

    async def __call__(
        self, method: str, path: str, body: Any = None, *, status: int = 200, key: str = OPS_KEY
    ) -> Any:
        raw = json.dumps(body, default=str).encode() if body is not None else b""
        full = f"/ops/v1/monitoring{path}"
        headers = sign(key.encode(), method, full, raw, stamp=OperatorStamp(operator_name="小李"))
        r = await self.http.request(
            method,
            full,
            content=raw,
            headers={
                **headers,
                "Content-Type": "application/json",
                "Accept-Language": self.locale,
            },
        )
        assert r.status_code == status, r.text
        return r.json() if r.content else None


@pytest.fixture
async def ops(world: World) -> AsyncIterator[Ops]:
    app = create_app(settings=world.m.settings, monitoring=world.m)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as http:
        yield Ops(http)


async def test_signature_is_required(ops: Ops) -> None:
    assert (await ops.http.get("/ops/v1/monitoring/configs")).status_code == 401
    await ops("GET", "/configs", key="wrong", status=401)
    assert (await ops.http.get("/healthz")).status_code == 200


async def test_life_of_a_config(ops: Ops, world: World) -> None:
    bot = str(world.message.create("group"))
    channel = await ops("POST", "/channels", {"name": "财务群", "kind": "bot", "bot_uuid": bot})
    body = definition(routes=[route(channel["channel_uuid"])]).model_dump(mode="json")
    uuid = (await ops("POST", "/configs", body))["config_uuid"]
    preview = await ops("POST", "/preview", {"definition": body})
    assert (preview["total_rows"], preview["rules"][0]["firing"]) == (1, [0])
    release = await ops("POST", f"/configs/{uuid}/publish")
    assert (release["status"], release["author"]) == ("applying", "小李")
    await world.m.releases.watch()
    await world.collect()
    (row,) = (await ops("GET", "/configs"))["data"]
    assert (row["state"], row["dirty"], row["channels"]) == ("on", False, ["财务群"])
    assert row["rules"] == ["模型费用 > 8,000 元 且 调用次数 > 50,000 次"]
    assert (row["collect"]["series"], row["release"]["status"]) == (2, "live")

    await ops("PUT", f"/configs/{uuid}", {**body, "every_minutes": 15}, status=204)
    one = await ops("GET", f"/configs/{uuid}")
    assert (one["live"]["every_minutes"], one["draft"]["every_minutes"]) == (5, 15)
    await ops("DELETE", f"/configs/{uuid}/draft", status=204)
    await ops("POST", f"/configs/{uuid}/rollback", {"version": 9}, status=404)
    refused = await ops("DELETE", f"/configs/{uuid}", status=409)
    assert refused["code"] == "CONFIG_RUNNING"
    await ops("POST", f"/configs/{uuid}/disable")
    await world.m.releases.watch()
    await ops("POST", f"/configs/{uuid}/enable")
    await world.m.releases.watch()
    await ops("POST", f"/configs/{uuid}/disable")
    await world.m.releases.watch()
    assert (await ops("GET", f"/configs/{uuid}/versions"))["total"] == 1
    await ops("DELETE", f"/configs/{uuid}", status=204)
    assert (await ops("GET", "/configs"))["total"] == 0


async def test_problems_come_back_with_their_place(ops: Ops) -> None:
    body = definition(rules=[]).model_dump(mode="json")
    uuid = (await ops("POST", "/configs", body))["config_uuid"]
    refused = await ops("POST", f"/configs/{uuid}/publish", status=422)
    assert refused["details"]["problems"][0]["field"] == "rules"


async def test_check_while_typing(ops: Ops) -> None:
    values = [{"column": "cost", "name": "费用", "unit": "元"}]
    ok = await ops("POST", "/check", {"expression": "cost > 8000", "values": values})
    assert ok == {"text": "费用 > 8,000 元", "error": None}
    bad = await ops("POST", "/check", {"expression": "cost", "values": values})
    assert (bad["text"], "缺少比较" in bad["error"]) == ("", True)


async def test_infinite_numbers_can_be_shown(ops: Ops, world: World) -> None:
    world.prometheus.answers["x"] = [({}, float("inf")), ({"a": "1"}, float("nan"))]
    body = {"name": "x", "source": "promql", "query": "x", "values": [{"column": "v"}]}
    found = await ops("POST", "/preview", {"definition": body})
    assert [r["v"] for r in found["rows"]] == ["inf", "nan"]


async def test_alertmanager_hook(ops: Ops, world: World) -> None:
    config = await world.publish(definition(routes=[route(await world.channel())]))
    await world.collect()
    now = world.clock().isoformat()
    body = {
        "receiver": "monitoring",
        "alerts": [{"status": "firing", "labels": world.fires(config, **A), "startsAt": now}],
    }
    for headers in ({}, {"Authorization": "Bearer wrong"}, {"Authorization": ALERT_TOKEN}):
        r = await ops.http.post("/internal/alerts", json=body, headers=headers)
        assert r.status_code == 401
    token = {"Authorization": f"Bearer {ALERT_TOKEN}"}
    for _ in range(2):
        r = await ops.http.post("/internal/alerts", json=body, headers=token)
        assert r.status_code == 204
    await world.m.alerts.settle()
    await world.notify()
    (one,) = (await ops("GET", "/alerts"))["data"]
    assert (one["object"], one["rule"]) == ("企业甲 / 模型 A", "费用偏高")
    assert "模型费用 > 8,000 元" in one["condition"]
    assert one["values"] == ["模型费用 8,030 元", "调用次数 51,200 次"]
    assert [(t["channel"], t["status"]) for t in one["told"]] == [("财务群", "sent")]

    uuids = {"alert_uuids": [one["alert_uuid"]]}
    await ops("POST", "/alerts/silence", {**uuids, "hours": 4, "reason": "在看"}, status=204)
    (one,) = (await ops("GET", "/alerts"))["data"]
    assert one["silence"]["by"] == "小李"
    await ops("POST", "/alerts/unsilence", uuids, status=204)
    (message,) = (await ops("GET", "/messages?status=sent"))["data"]
    await ops("POST", f"/messages/{message['message_uuid']}/retry", status=404)
    await ops("POST", f"/configs/{config}/disable")
    await world.m.alerts.settle()
    (gone,) = (await ops("GET", "/alerts/history?days=7"))["data"]
    assert (gone["name"], gone["ended_at"] is not None) == ("企业本月模型费用偏高", True)


async def test_base_alert_is_named_by_its_labels(ops: Ops, world: World) -> None:
    labels = {"namespace": "atlas-system", "container": "report", "service": "report"}
    world.alertmanager.firing = [
        {**labels, "alertname": "容器反复重启", "severity": "critical", "cause": "usercenter"}
    ]
    await world.sync()
    (one,) = (await ops("GET", "/alerts"))["data"]
    assert (one["kind"], one["name"], one["service"]) == ("base", "容器反复重启", "report")
    assert one["object"] == "report / atlas-system"


async def test_base_rules(ops: Ops, world: World) -> None:
    await world.publish(definition())
    world.prometheus.base = [
        {
            "name": "服务没起来",
            "type": "alerting",
            "query": "up == 0",
            "duration": 120,
            "state": "firing",
            "labels": {"severity": "critical"},
            "annotations": {
                "summary": "{{ .Labels.service }} 连着 2 分钟取不到指标",
                "description": "连着 2 分钟取不到指标",
            },
        }
    ]
    (rule,) = (await ops("GET", "/base-rules"))["data"]
    assert (rule["name"], rule["hold_seconds"], rule["firing"]) == ("服务没起来", 120, True)
    world.prometheus.down = True
    down = await ops("GET", "/base-rules", status=503)
    assert "指标库（Prometheus）暂时不可用" in down["message"]


async def test_channel_test_says_why_it_failed(ops: Ops, world: World) -> None:
    from atlas_monitoring.notify import SendFailed

    channel = await world.channel()
    assert (await ops("POST", f"/channels/{channel}/test")) == {"error": None}
    world.sender.fail = SendFailed("对方拒绝了")
    assert (await ops("POST", f"/channels/{channel}/test")) == {"error": "对方拒绝了"}


async def test_start_and_stop(world: World) -> None:
    app = create_app(settings=world.m.settings, monitoring=world.m)
    async with app.router.lifespan_context(app):
        channels = await world.m.channels.all()
        assert [c.name for c in channels] == ["运维群"]
