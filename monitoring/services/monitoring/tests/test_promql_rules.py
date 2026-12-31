from __future__ import annotations

from typing import Any

import pytest
from atlas_monitoring.authoring.builtin import BUILTIN
from kit import DISK, NODE_1, NODE_2, City, rule, when


def disk(*conditions: dict[str, Any], **changes: Any) -> dict[str, Any]:
    column = {"name": "value", "title": "磁盘使用率", "unit": "%"}
    return rule(
        *conditions, **{"name": "磁盘快满了", "query": DISK, "columns": [column], **changes}
    )


async def test_life_of_a_metric_rule(city: City) -> None:
    chen = city.chen()
    group = await chen.channel("平台值班群")
    city.prometheus.answers[DISK] = [(NODE_1, 81.2), (NODE_2, 40)]
    ran = await chen("POST", "/rules/run", {"engine": "promql", "query": DISK})
    assert [(c["name"], c["kind"]) for c in ran["columns"]] == [
        ("device", "text"),
        ("node", "text"),
        ("value", "number"),
    ]
    assert (ran["data_until"], ran["executed"]) == (None, None)

    d = disk(when("value >= 80", group, level="critical", hold=5), when("value >= 75", group))
    rule_uuid = await chen.save(d, engine="promql")
    applied = await chen.rule(rule_uuid)
    assert (applied["state"], applied["release"]) == ("on", "applying")
    first, second = city.files.rules(rule_uuid)
    assert (first["expr"], first["for"]) == (f"({DISK}\n) >= 80", "5m")
    assert first["labels"]["severity"] == "critical"
    assert "for" not in second
    assert first["annotations"]["title"] == "磁盘快满了"
    assert "磁盘使用率 ≥ 80%，持续 5 分钟" in first["annotations"]["summary"]
    await city.m.releases.watch()
    assert (await chen.rule(rule_uuid))["release"] == "live"

    city.fires(rule_uuid, 1, **NODE_1)
    await city.sync()
    (alert,) = await chen.firing()
    assert (alert["object"], alert["value"], alert["level"]) == ("sda · node-1", "81.2%", "warning")
    assert (await chen("GET", f"/alerts/{alert['alert_uuid']}"))["views"] == []
    await city.notify()
    (told,) = chen.told()
    assert told["title"] == "【监控告警·警告】磁盘快满了"
    assert "触发时间 2026-12-30 14:30" in told["text"]
    city.fires(rule_uuid, 0, **NODE_1)
    await city.sync()
    await city.notify()
    assert [n["title"][6:8] for n in chen.told()] == ["警告", "严重"]
    trend = (await chen("GET", f"/alerts/{alert['alert_uuid']}/trend"))["data"]
    assert [p["value"] for p in trend["points"]] == [81.2, 81.2]

    city.alertmanager.firing.clear()
    await city.sync()
    assert len(await chen.firing()) == 1
    city.prometheus.answers[DISK] = [(NODE_1, 60)]
    city.prometheus.down = True
    await city.sync()
    assert len(await chen.firing()) == 1
    city.prometheus.down = False
    await city.sync()
    (gone,) = await chen.ended()
    assert gone["end_reason"] == "back"


async def test_rule_that_never_loads_is_put_back(city: City) -> None:
    chen = city.chen()
    group = await chen.channel()
    city.prometheus.answers[DISK] = [(NODE_1, 60)]
    rule_uuid = await chen.save(disk(when("value >= 80", group)), engine="promql")
    await city.m.releases.watch()
    city.files.reloads = False
    revision = (await chen.rule(rule_uuid))["revision"]
    change = {
        "engine": "promql",
        "definition": disk(when("value >= 90", group)),
        "revision": revision,
        "publish": True,
    }
    await chen("PUT", f"/rules/{rule_uuid}", change)
    busy = {"engine": "promql", "definition": disk(when("value > 1", group), name="另一条")}
    again = await chen("POST", "/rules", {**busy, "publish": True}, status=409)
    assert again["code"] == "RELEASE_BUSY"
    city.clock.forward(minutes=4)
    await city.m.releases.watch()
    one = await chen.rule(rule_uuid)
    assert (one["release"], one["trouble"]) == ("reverted", "Prometheus 一直没有换上新规则")
    assert (one["live_version"], one["dirty"]) == (1, True)
    assert ">= 80" in city.files.text and ">= 90" not in city.files.text


async def test_what_prometheus_refuses(city: City) -> None:
    chen = city.chen()
    group = await chen.channel()
    bad = {"engine": "promql", "query": "sum(up"}
    assert (await chen("POST", "/rules/run", bad, status=422))["code"] == "PROMQL_REFUSED"
    city.prometheus.answers["up"] = [({"job": "a", "service": "x"}, 1), ({"service": "x"}, 1)]
    city.files.refuse = "第 3 行写错了"
    d = disk(when("value == 0", group), query="up")
    body = {"engine": "promql", "definition": d, "publish": True}
    assert (await chen("POST", "/rules", body, status=422))["code"] == "RULES_REFUSED"
    city.files.refuse = None
    city.prometheus.answers["up"] = [({"rule": "x"}, 1)]
    refused = await chen("POST", "/rules", body, status=422)
    assert "由系统使用" in refused["details"]["problems"][0]["message"]
    city.files.unwritable = True
    city.prometheus.answers["up"] = [({"job": "a"}, 1)]
    await chen("POST", "/rules", body, status=503)
    assert (await chen("GET", "/rules"))["total"] == 0


async def test_builtin_rules_are_added_and_restored(city: City) -> None:
    chen = city.chen()
    await city.adopt()
    listed = await chen("GET", "/rules", limit=50)
    assert (listed["total"], listed["used"]) == (len(BUILTIN), 0)
    assert all(r["builtin"] and r["state"] == "on" for r in listed["data"])
    assert {c for r in listed["data"] for c in r["channels"]} == {"平台运维群"}
    writes = city.files.writes
    await city.adopt()
    assert city.files.writes == writes

    disks = next(r for r in listed["data"] if r["name"] == "磁盘使用率偏高")
    path = f"/rules/{disks['rule_uuid']}"
    one = await chen("GET", path)
    ops = one["definition"]["conditions"][0]["channels"]
    query = one["definition"]["query"]
    city.prometheus.answers[query] = [(NODE_1, 50)]
    d = {**one["definition"], "conditions": [when("value >= 95", level="critical")]}
    body = {"engine": "promql", "definition": d, "revision": one["revision"], "publish": True}
    await chen("PUT", path, body)
    changed = await chen("GET", path)
    assert (changed["customized"], changed["default_changed"]) == (True, False)
    assert changed["definition"]["conditions"][0]["channels"] == ops
    await chen("DELETE", path, status=409)
    await city.m.releases.watch()
    await chen("POST", f"{path}/restore", {"revision": changed["revision"]})
    back = await chen("GET", path)
    assert back["customized"] is False
    assert [c["when"] for c in back["definition"]["conditions"]] == ["value >= 75", "value >= 80"]
    await city.m.releases.watch()
    await chen("POST", f"{path}/disable")
    assert city.files.rules(disks["rule_uuid"]) == []
    await city.m.releases.watch()
    copied = (await chen("POST", f"{path}/copy"))["rule_uuid"]
    twin = await chen("GET", f"/rules/{copied}")
    assert (twin["builtin"], twin["name"]) == (False, "磁盘使用率偏高 副本")


async def test_new_default_is_pointed_out(city: City, monkeypatch: pytest.MonkeyPatch) -> None:
    from dataclasses import replace

    chen = city.chen()
    await city.adopt()
    newer = replace(BUILTIN["memory_usage"], query="up")
    monkeypatch.setattr(
        "atlas_monitoring.authoring.service.BUILTIN", {**BUILTIN, "memory_usage": newer}
    )
    rows = (await chen("GET", "/rules", limit=50))["data"]
    assert [r["name"] for r in rows if r["default_changed"]] == ["内存快满"]


async def test_ops_group_is_told_by_alertmanager(city: City) -> None:
    chen = city.chen()
    group = await chen.channel("值班群")
    await city.adopt()
    rows = (await chen("GET", "/rules", limit=50))["data"]
    down = next(r for r in rows if r["name"] == "服务不可用")["rule_uuid"]
    query = (await chen.rule(down))["definition"]["query"]
    city.prometheus.answers[query] = [({"service": "atlas-report"}, 0)]
    city.fires(down, 0, service="atlas-report", builtin="service_down")
    await city.sync()
    await city.notify()
    assert city.around.ops_group == []
    (alert,) = await chen.firing()
    assert (alert["name"], alert["service"]) == ("服务不可用", "atlas-report")

    mine = await chen.save(
        disk(when("value == 0", group, *(await _ops_group(chen))), query=query), engine="promql"
    )
    await city.m.releases.watch()
    city.fires(mine, 0, service="atlas-report")
    await city.sync()
    await city.notify()
    assert len(chen.told()) == 1
    (text,) = city.around.ops_group
    assert text.startswith("【监控告警·警告】磁盘快满了")


async def _ops_group(chen: Any) -> list[str]:
    choices = (await chen("GET", "/channels/choices"))["data"]
    return [c["channel_uuid"] for c in choices if c["fixed"]]


async def test_silence_goes_to_alertmanager(city: City) -> None:
    chen = city.chen()
    group = await chen.channel()
    city.prometheus.answers[DISK] = [(NODE_1, 90)]
    rule_uuid = await chen.save(disk(when("value >= 80", group)), engine="promql")
    await city.m.releases.watch()
    fired = city.fires(rule_uuid, 0, **NODE_1)
    await city.sync()
    (alert,) = await chen.firing()
    path = f"/alerts/{alert['alert_uuid']}/silence"
    await chen("PUT", path, {"until": "2026-12-31", "reason": "在扩容"})
    (silence,) = city.alertmanager.silences.values()
    said = {m["name"]: m["value"] for m in silence["matchers"]}
    assert said["rule"] == rule_uuid and said["node"] == fired["node"]
    await chen("DELETE", path)
    assert city.alertmanager.silences == {}
