from __future__ import annotations

from datetime import date
from typing import Any
from uuid import UUID, uuid4

from atlas_monitoring.adoption.old import (
    OldCatalogue,
    OldChannel,
    OldConfig,
    OldConfigVersion,
    OldRule,
    OldRuleVersion,
)
from atlas_monitoring.alerts import Alert
from atlas_tenancy import TenantScope
from kit import DISK, NODE_1, City
from view_lake import NORTH, USAGE

CATALOG: dict[str, Any] = {
    "timezone": "Asia/Shanghai",
    "categories": [{"key": "cost", "title": {"zh-CN": "费用", "en-US": "Cost"}}],
    "tables": [
        {
            "table": USAGE,
            "deadline": "07:00",
            "metrics": [
                {
                    "key": "model_cost",
                    "category": "cost",
                    "title": {"zh-CN": "模型费用", "en-US": "Model cost"},
                    "unit": {"zh-CN": "元", "en-US": "CNY"},
                    "digits": 2,
                    "add": ["cost"],
                },
                {
                    "key": "model_failures",
                    "category": "cost",
                    "title": {"zh-CN": "失败率", "en-US": "Failure rate"},
                    "unit": {"zh-CN": "%", "en-US": "%"},
                    "digits": 1,
                    "add": ["call_count"],
                    "subtract": ["success_count"],
                    "per": ["call_count"],
                    "times": "100",
                },
            ],
            "dimensions": [
                {
                    "key": "dept",
                    "title": {"zh-CN": "部门"},
                    "id": "dept_uuid",
                    "name": "dept_name",
                }
            ],
        }
    ],
}


def _metric(channel: str, value: float = 50, **changes: Any) -> dict[str, Any]:
    level = {"level": "warning", "op": "above", "value": value, "channels": [channel]}
    return {"metric": "model_cost", "span": "yesterday", "levels": [level], **changes}


async def _old_rule(city: City, name: str, d: dict[str, Any], state: str = "on") -> UUID:
    rule_uuid = uuid4()
    common = {"updated_by": "林溪", "updated_by_uid": "u"}
    with TenantScope.enter(NORTH):
        async with city.m.sessions() as s, s.begin():
            s.add(
                OldRule(
                    rule_uuid=rule_uuid,
                    name=name,
                    state=state,
                    category="cost",
                    live_version=1 if state != "draft" else None,
                    draft=d if state == "draft" else None,
                    **common,
                )
            )
            if state != "draft":
                s.add(
                    OldRuleVersion(
                        rule_uuid=rule_uuid,
                        version=1,
                        definition=d,
                        summary="新建",
                        author="林溪",
                        author_uid="u",
                    )
                )
    return rule_uuid


async def _old_alert(city: City, rule_uuid: UUID, name: str, value: float, **more: Any) -> None:
    unit, title = {"zh-CN": "元"}, {"zh-CN": "模型费用"}
    with TenantScope.enter(NORTH):
        async with city.m.sessions() as s, s.begin():
            s.add(
                Alert(
                    **{
                        "rule_uuid": rule_uuid,
                        "rule_name": name,
                        "category": "cost",
                        "object_key": "a1-研发部",
                        "object_name": "研发部",
                        "open_key": f"{rule_uuid}:a1-研发部",
                        "level": "warning",
                        "value": value,
                        "about": {"metric": title, "unit": unit, "op": "above", "threshold": 50},
                        "data_date": date(2026, 12, 29),
                        "started_on": date(2026, 12, 29),
                        "started_at": city.clock(),
                        "told_level": "warning",
                        "told_on": date(2026, 12, 30),
                        "views": "-",
                        "version": 0,
                        **more,
                    }
                )
            )


async def test_company_rules_become_the_same_sql(city: City) -> None:
    lin = city.lin()
    group = await lin.channel()
    async with city.m.sessions() as s, s.begin():
        s.add(OldCatalogue(provider="dataplatform", content=CATALOG))
    same = await _old_rule(city, "部门费用", _metric(group, group="dept"))
    await _old_alert(city, same, "部门费用", 90)
    differs = await _old_rule(city, "对不上的", _metric(group, group="dept", span="month"))
    await _old_alert(city, differs, "对不上的", 1)
    draft = await _old_rule(city, "草稿", _metric(group, metric="model_failures"), "draft")
    lost = await _old_rule(city, "指标没了", _metric(group, metric="gone"))
    off = await _old_rule(city, "停用的", _metric(group), "off")
    await city.adopt()
    await city.tick()

    rows = {r["rule_uuid"]: r for r in (await lin("GET", "/rules"))["data"]}
    states = {
        rows[str(u)]["name"]: (rows[str(u)]["state"], rows[str(u)]["trouble"])
        for u in (same, differs, draft, lost, off)
        if str(u) in rows
    }
    assert states == {
        "部门费用": ("on", None),
        "对不上的": ("draft", "迁移后的查询语句与原规则结果不一致，请核对后发布"),
        "草稿": ("draft", None),
        "指标没了": ("draft", "原规则无法自动迁移为查询语句，请修改后发布"),
        "停用的": ("off", None),
    }
    one = await lin.rule(str(same))
    assert "SUM(`cost`)" in one["definition"]["query"]
    assert rows[str(same)]["conditions"] == [{"level": "warning", "text": "费用 > 50 元"}]
    drafted = rows[str(draft)]["conditions"]
    assert drafted == [{"level": "warning", "text": "失败率 > 50%"}]
    (alert,) = await lin.firing()
    assert (alert["name"], alert["object"], alert["value"]) == ("部门费用", "研发部", "90 元")
    assert lin.told() == []
    ended = await lin.ended()
    assert [(a["name"], a["end_reason"], a["condition"]) for a in ended] == [
        ("对不上的", "stopped", "模型费用 > 50 元")
    ]
    await city.adopt()
    assert (await lin("GET", "/rules"))["total"] == 5


async def test_platform_settings_move_once(city: City) -> None:
    chen = city.chen()
    bot = UUID(chen.company.bot("group", "财务群"))
    channel, fixed = uuid4(), uuid4()
    more = {"addresses": [], "people": []}
    d = {
        "name": "磁盘",
        "query": DISK,
        "dimensions": [{"column": "node", "name": "机器"}],
        "values": [{"column": "used", "name": "使用率", "unit": "%"}],
        "rules": [
            {"id": "a", "name": "偏高", "expression": "used > 80", "hold_minutes": 5},
        ],
        "routes": [
            {
                "channel_uuid": str(channel),
                "level": "critical",
                "repeat": "hourly",
                "hours": "any",
                "dimension": "node",
                "equals": "node-1",
            },
            {"channel_uuid": str(fixed), "level": "warning", "repeat": "once", "hours": "any"},
        ],
    }
    kept = uuid4()
    async with city.m.sessions() as s, s.begin():
        s.add_all(
            [
                OldChannel(
                    channel_uuid=channel,
                    name="财务群",
                    kind="bot",
                    bot_uuid=bot,
                    fixed=False,
                    system_alerts="critical",
                    **more,
                ),
                OldChannel(
                    channel_uuid=fixed,
                    name="运维群",
                    kind="bot",
                    fixed=True,
                    system_alerts="all",
                    **more,
                ),
                OldConfig(
                    config_uuid=kept, name="磁盘", state="on", live_version=1, updated_by="陈默"
                ),
                OldConfigVersion(
                    config_uuid=kept, version=1, definition=d, summary="新建", author="陈默"
                ),
                OldConfig(
                    config_uuid=uuid4(),
                    name="旧的 SQL",
                    state="off",
                    draft={"query": "SELECT 1", "values": []},
                    updated_by="陈默",
                ),
            ]
        )
    await city.adopt()
    rows = {r["name"]: r for r in (await chen("GET", "/rules", limit=50))["data"]}
    moved = await chen.rule(str(kept))
    assert [
        (c["when"], c["level"], c["hold_minutes"]) for c in moved["definition"]["conditions"]
    ] == [
        ("(value > 80) and node == 'node-1'", "critical", 5),
        ("value > 80", "warning", 5),
    ]
    assert rows["磁盘"]["channels"] == ["财务群", "平台运维群"]
    assert rows["旧的 SQL"]["trouble"] == "原规则无法自动迁移为查询语句，请修改后发布"
    assert set(rows["服务不可用"]["channels"]) == {"平台运维群", "财务群"}
    assert rows["内存快满"]["channels"] == ["平台运维群"]
    first, _ = city.files.rules(str(kept))
    assert '"node", "node' in first["expr"]
    city.fires(str(kept), 0, **NODE_1)
    await city.adopt()
    assert (await chen("GET", "/rules", limit=50))["total"] == len(rows)
