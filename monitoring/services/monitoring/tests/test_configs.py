from __future__ import annotations

from typing import Any
from uuid import uuid4

import pytest
from atlas_monitoring.configs.definition import changes, problems, routes_for
from atlas_monitoring.errors import Conflict, NotFound
from fakes import A, B, World, definition, route


def fields(**changed: Any) -> list[str]:
    return [p.field for p in problems(definition(**changed), [])]


def rule(**changed: Any) -> dict[str, Any]:
    return {"id": "r", "name": "规则", "expression": "failures > 1", **changed}


def test_a_complete_one_has_no_problems() -> None:
    assert fields() == []


@pytest.mark.parametrize(
    ("changed", "where"),
    [
        ({"name": ""}, ["name"]),
        ({"query": ""}, ["query"]),
        ({"rules": []}, ["rules"]),
        ({"rules": [rule(expression="x > 1")]}, ["rules.0"]),
        ({"rules": [rule(), rule(id="s")]}, ["rules.0", "rules.1"]),
        ({"dimensions": [{"column": "企业"}]}, ["dimensions.0"]),
        ({"dimensions": [{"column": "failures"}]}, ["dimensions.0", "values.0"]),
        ({"routes": [{}]}, ["routes.0"]),
        ({"routes": [route(uuid4())]}, ["routes.0"]),
    ],
)
def test_problems_say_where(changed: dict[str, Any], where: list[str]) -> None:
    assert fields(**changed) == where


def test_one_value_and_no_reserved_labels() -> None:
    two = [{"column": "failures"}, {"column": "calls"}]
    found = fields(values=two, dimensions=[{"column": "config"}])
    assert found == ["values", "dimensions.0"]


def test_routes() -> None:
    finance, tenant = uuid4(), uuid4()
    d = definition(
        routes=[
            route(finance),
            route(finance, repeat="once"),
            route(tenant, dimension="provider", equals="供应商甲", level="warning"),
            route(tenant, rules=["other"]),
        ]
    )
    hit = routes_for(d, "failing", {"provider": "供应商甲"})
    assert [(r.channel_uuid, r.repeat.value) for r in hit] == [
        (finance, "hourly"),
        (tenant, "hourly"),
    ], "同一个人同一级别对上两条，只算前面那条"
    assert len(routes_for(d, "failing", {"provider": "供应商乙"})) == 1
    (only,) = routes_for(definition(), "failing", {})
    assert only.channel_uuid is None, "一条都没对上：固定的运维群"


def test_what_changed() -> None:
    old = definition()
    assert changes(None, old) == "新建"
    assert changes(old, old) == "无变更"
    new = definition(
        query="up",
        rules=[
            {**old.rules[0].model_dump(), "expression": "failures > 9000", "hold_minutes": 3},
            rule(),
        ],
    )
    said = changes(old, new)
    for part in ("修改查询语句", "→ failures > 9000", "持续 0 分钟 → 3 分钟", "新增条件"):
        assert part in said


async def test_drafts(world: World) -> None:
    configs = world.m.configs
    row = await configs.create(definition(query=""), "小李")
    with pytest.raises(Conflict):
        await configs.create(definition(), "小李")
    await configs.save(row.config_uuid, definition(name="改名"), "小王")
    saved = await configs.get(row.config_uuid)
    assert (saved.name, saved.updated_by, saved.live_version) == ("改名", "小王", None)
    with pytest.raises(Conflict):
        await configs.discard(row.config_uuid, "小李")
    rows, total = await configs.page(search="改", offset=0, limit=10)
    assert (len(rows), total) == (1, 1)
    await configs.delete(row.config_uuid)
    with pytest.raises(NotFound):
        await configs.get(row.config_uuid)


async def test_discarding_goes_back_to_what_is_live(world: World) -> None:
    config = await world.publish(definition())
    await world.m.configs.save(config, definition(name="改了一半"), "小李")
    await world.m.configs.discard(config, "小李")
    row = await world.m.configs.get(config)
    assert (row.name, row.draft) == ("模型调用失败偏多", None)


async def test_preview_shows_who_would_get_what(world: World) -> None:
    channel = await world.channel()
    world.counts((A, 120), (B, 5))
    found = await world.m.configs.preview(definition(routes=[route(channel)]), [channel])
    assert found.problems == []
    assert found.rules[0].firing == [0]
    assert found.rules[0].text == "失败次数 > 100 次"
    (to,) = found.routes
    assert (to.channel_uuid, to.objects) == (channel, 1)
    assert to.message.title == "【平台告警·严重】模型调用失败偏多"
    assert "供应商甲 / 模型 A：失败次数 120 次" in to.message.body


async def test_preview_works_before_everything_is_filled_in(world: World) -> None:
    found = await world.m.configs.preview(definition(dimensions=[], rules=[], values=[]), [])
    assert [c.name for c in found.result.columns] == ["model", "provider", "value"]
    assert "未设置为分组字段或数值字段" in found.problems[-1].message


async def test_preview_counts_the_past_week(world: World) -> None:
    query = "sum by (model) (errors)"
    d = definition(
        query=query,
        dimensions=[{"column": "model"}],
        values=[{"column": "errors", "name": "失败"}],
        rules=[{"id": "r", "name": "多", "expression": "errors > 5", "hold_minutes": 10}],
    )
    empty = await world.m.configs.preview(d, [])
    assert empty.problems == [], "没查到数时看不出有哪些标签，不算错"
    world.prometheus.answers[query] = [({"model": "A"}, 9), ({"model": "B"}, float("inf"))]
    world.prometheus.past = [600, 900, 1200, 1500, 86400]
    found = await world.m.configs.preview(d, [], backtest=True)
    assert (found.rules[0].firing, found.rules[0].past_week) == ([0, 1], 1)
