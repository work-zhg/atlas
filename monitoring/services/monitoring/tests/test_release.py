"""发布：检查、写规则文件、等 Prometheus 换上、没换上就放回去；停用、启用、回滚。"""

from __future__ import annotations

import pytest
import yaml
from atlas_monitoring.configs import ConfigState
from atlas_monitoring.errors import Conflict, Invalid, Unavailable
from atlas_monitoring.release import ReleaseStatus
from atlas_monitoring.release.store import Promtool
from fakes import World, definition
from sqlalchemy.exc import IntegrityError


async def status(world: World, config: object) -> str:
    return (await world.m.releases.latest([config]))[config].status  # type: ignore[list-item,index]


def costlier(limit: int = 9000) -> object:
    return definition(
        rules=[{"id": "cost", "name": "费用偏高", "expression": f"model_cost > {limit}"}]
    )


async def test_publish(world: World) -> None:
    config = await world.publish(definition(), settle=False)
    row = await world.m.configs.get(config)
    assert (row.state, row.live_version, row.draft) == ("on", 1, None)
    assert await status(world, config) == ReleaseStatus.APPLYING
    await world.m.releases.watch()
    assert await status(world, config) == ReleaseStatus.LIVE
    (group,) = [g for g in world.files.groups() if g["name"] == f"biz/{config}"]
    (rule,) = group["rules"]
    assert rule["labels"] == {"origin": "business", "config": str(config), "rule": "cost"}
    assert f'biz_model_cost{{config="{config}"}}' in rule["expr"]
    assert "for" not in rule


async def test_hold_minutes(world: World) -> None:
    rules = [{"id": "r", "name": "r", "expression": "model_cost > 1", "hold_minutes": 3}]
    await world.publish(definition(rules=rules))
    assert world.files.groups()[1]["rules"][0]["for"] == "3m"


async def test_nothing_changes_when_the_check_fails(world: World) -> None:
    world.files.refuse = "写错了"
    with pytest.raises(Invalid):
        await world.publish(definition())
    ((row,), _) = await world.m.configs.page(search="", offset=0, limit=10)
    assert (row.state, row.live_version) == (ConfigState.DRAFT, None)
    assert row.draft is not None
    assert world.files.writes == 0
    assert await world.m.releases.latest([row.config_uuid]) == {}
    world.files.refuse = None
    await world.m.releases.publish(row.config_uuid, [], "小李")


async def test_incomplete_drafts_are_refused(world: World) -> None:
    with pytest.raises(Invalid) as caught:
        await world.publish(definition(rules=[]))
    assert caught.value.details["problems"] == [
        {"field": "rules", "message": "至少要有一条告警规则"}
    ]


async def test_one_release_at_a_time(world: World) -> None:
    await world.publish(definition(), settle=False)
    with pytest.raises(Conflict) as caught:
        await world.publish(definition(name="另一条"))
    assert caught.value.code == "RELEASE_BUSY"
    await world.m.releases.watch()
    ((other, _), _) = await world.m.configs.page(search="", offset=0, limit=10)
    await world.m.releases.publish(other.config_uuid, [], "小李")


async def test_put_back_when_prometheus_never_loads_it(world: World) -> None:
    config = await world.publish(definition())
    before = world.files.text
    world.files.reloads = False
    await world.m.configs.save(config, costlier(), "小李")
    await world.m.releases.publish(config, [], "小李")
    world.clock.forward(seconds=100)
    await world.m.releases.watch()
    assert await status(world, config) == ReleaseStatus.APPLYING
    world.clock.forward(seconds=100)
    await world.m.releases.watch()
    assert await status(world, config) == ReleaseStatus.REVERTED
    assert world.files.text == before
    row = await world.m.configs.get(config)
    assert (row.state, row.live_version) == ("on", 1)
    assert row.draft_definition == costlier(), "这次的修改留成草稿"
    assert (await world.m.configs.versions(config, offset=0, limit=10))[1] == 1


async def test_a_draft_saved_meanwhile_survives(world: World) -> None:
    config = await world.publish(definition())
    world.files.reloads = False
    await world.m.configs.save(config, costlier(9000), "小李")
    await world.m.releases.publish(config, [], "小李")
    await world.m.configs.save(config, costlier(9999), "小王")
    world.clock.forward(seconds=300)
    await world.m.releases.watch()
    assert (await world.m.configs.get(config)).draft_definition == costlier(9999)


async def test_first_release_put_back_is_a_draft_again(world: World) -> None:
    world.files.reloads = False
    config = await world.publish(definition(), settle=False)
    world.clock.forward(seconds=300)
    await world.m.releases.watch()
    row = await world.m.configs.get(config)
    assert (row.state, row.live_version, row.draft is None) == ("draft", None, False)
    assert await world.m.metrics.of([config]) == {}


async def test_unwritable_rules_put_the_database_back(world: World) -> None:
    world.files.unwritable = True
    with pytest.raises(Unavailable):
        await world.publish(definition())
    ((row,), _) = await world.m.configs.page(search="", offset=0, limit=10)
    assert (row.state, row.draft is None) == ("draft", False)
    assert await status(world, row.config_uuid) == ReleaseStatus.REVERTED


async def test_disable_enable(world: World) -> None:
    config = await world.publish(definition())
    with pytest.raises(Conflict):
        await world.m.configs.delete(config)
    await world.m.releases.disable(config, "小李")
    await world.m.releases.watch()
    assert (world.files.names(), await world.m.metrics.of([config])) == (set(), {})
    with pytest.raises(Conflict):
        await world.m.releases.disable(config, "小李")
    await world.m.releases.enable(config, [], "小李")
    await world.m.releases.watch()
    assert world.files.names() == {str(config)}
    assert (await world.m.configs.get(config)).live_version == 1


async def test_rollback_keeps_the_draft(world: World) -> None:
    config = await world.publish(definition())
    await world.m.configs.save(config, costlier(), "小李")
    await world.m.releases.publish(config, [], "小李")
    await world.m.releases.watch()
    await world.m.configs.save(config, costlier(7000), "小李")
    with pytest.raises(Conflict):
        await world.m.releases.rollback(config, 2, [], "小李")
    await world.m.releases.rollback(config, 1, [], "小李")
    row = await world.m.configs.get(config)
    assert (row.live_version, row.draft_definition) == (3, costlier(7000))
    versions, _ = await world.m.configs.versions(config, offset=0, limit=10)
    assert versions[0].summary == "回滚到第 1 版"
    assert (await world.m.configs.live())[config] == definition()


async def test_keeper_rewrites_a_lost_file(world: World) -> None:
    config = await world.publish(definition())
    writes = world.files.writes
    await world.m.releases.keep()
    assert world.files.writes == writes
    world.files.loaded = ""
    await world.m.releases.keep()
    assert world.files.names() == {str(config)}


async def test_groups_keep_their_names(world: World) -> None:
    """Prometheus 按组名接着用原来的状态：改了甲，乙那一组一个字都不变。"""
    first = await world.publish(definition())
    group = next(g for g in world.files.groups() if g["name"].endswith(str(first)))
    await world.publish(definition(name="另一条"))
    assert group in world.files.groups()


async def test_promtool(tmp_path: object) -> None:
    folder = __import__("pathlib").Path(str(tmp_path))
    tool = folder / "promtool"
    tool.write_text('#!/bin/sh\ngrep -q bad "$3" && echo "$3: bad rule" && exit 1\nexit 0\n')
    tool.chmod(0o755)
    await Promtool(str(tool)).check(yaml.safe_dump({"groups": []}))
    with pytest.raises(Invalid) as caught:
        await Promtool(str(tool)).check("bad")
    assert caught.value.message == "规则检查没通过：规则文件: bad rule"
    with pytest.raises(Unavailable):
        await Promtool(str(folder / "missing")).check("")


async def test_rolling_back_to_a_name_that_is_taken(world: World) -> None:
    config = await world.publish(definition(name="甲"))
    await world.m.configs.save(config, definition(name="乙"), "小李")
    await world.m.releases.publish(config, [], "小李")
    await world.m.releases.watch()
    await world.publish(definition(name="甲"))
    try:
        await world.m.releases.rollback(config, 1, [], "小李")
    except Conflict as exc:
        assert exc.code == "NAME_TAKEN"
    except IntegrityError:  # pragma: no cover
        pytest.fail("要翻译成看得懂的错误")
    else:
        pytest.fail("名称重复了却发布成功")
