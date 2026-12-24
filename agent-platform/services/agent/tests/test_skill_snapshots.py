"""技能应用拉不到时用上一次的目录：重启过的实例从 Redis 取。不连库、不连 Redis。"""

from __future__ import annotations

import logging
import time
from typing import Any

import pytest
from atlas_agent.providers.filesystem.skill_copy import SkillResolver
from atlas_agent.skills.client import SkillServiceUnavailable
from atlas_agent.skills.directory import (
    CatalogSnapshot,
    HttpSkillDirectory,
    RedisSnapshots,
    StatusCache,
)
from atlas_engine.contracts.spec import SkillRefSpec


class SkillApp:
    """技能应用：demo 有两版，可以下架、可以整个坏掉。"""

    def __init__(self) -> None:
        self.status = {1: "published", 2: "published"}
        self.down = False

    async def get(self, path: str) -> list[dict[str, Any]]:
        assert path == "/internal/skills/catalog"
        if self.down:
            raise SkillServiceUnavailable("连不上")
        versions = [{"version": v, "status": s} for v, s in self.status.items()]
        return [{"slug": "demo", "source": "builtin", "latest": 2, "versions": versions}]


class FakeRedis:
    def __init__(self) -> None:
        self.data: dict[str, str] = {}
        self.broken = False

    async def get(self, key: str) -> str | None:
        if self.broken:
            raise ConnectionError("redis 连不上")
        return self.data.get(key)

    async def set(self, key: str, value: str, *, ex: int) -> None:
        if self.broken:
            raise ConnectionError("redis 连不上")
        assert ex > 86_400
        self.data[key] = value


def instance(app: SkillApp, redis: FakeRedis, *, ttl_s: float = 0) -> HttpSkillDirectory:
    """一个刚启动的实例：内存里什么都没有。"""
    return HttpSkillDirectory(
        app,  # type: ignore[arg-type]
        cache_dir=None,
        status_ttl_s=ttl_s,
        snapshots=RedisSnapshots(lambda: redis),
    )


async def test_a_restarted_instance_still_knows_what_was_withdrawn() -> None:
    """★ 技能应用坏了、实例又重启：之前下架的版本不能因此放出来。"""
    app, redis = SkillApp(), FakeRedis()
    app.status[1] = "revoked"
    await instance(app, redis).revoked()
    app.down = True
    restarted = instance(app, redis)
    assert await restarted.revoked() == frozenset({("demo", 1)})
    refs = [SkillRefSpec(slug="demo", version=1)]
    assert await SkillResolver(restarted).resolve(refs) == (
        [],
        [{"slug": "demo", "version": 1, "reason": "revoked"}],
    )


async def test_the_newest_result_wins_no_matter_which_instance_got_it() -> None:
    app, redis = SkillApp(), FakeRedis()
    mine, other = instance(app, redis), instance(app, redis)
    assert await mine.revoked() == frozenset()
    app.status[2] = "revoked"
    await other.revoked()
    app.down = True
    assert await mine.revoked() == frozenset({("demo", 2)})


async def test_redis_trouble_does_not_stop_a_working_skill_app() -> None:
    app, redis = SkillApp(), FakeRedis()
    redis.broken = True
    directory = instance(app, redis)
    assert [c.slug for c in await directory.catalog()] == ["demo"]
    app.down = True  # Redis 也坏着：用自己手里的
    assert [c.slug for c in await directory.catalog()] == ["demo"]


async def test_never_fetched_anywhere_is_still_an_error() -> None:
    app = SkillApp()
    app.down = True
    with pytest.raises(SkillServiceUnavailable):
        await instance(app, FakeRedis()).revoked()


@pytest.mark.parametrize(("age", "level"), [(60, logging.WARNING), (3600, logging.ERROR)])
async def test_a_long_outage_is_logged_as_an_error(
    age: float, level: int, caplog: pytest.LogCaptureFixture
) -> None:
    app, redis = SkillApp(), FakeRedis()
    await instance(app, redis).revoked()
    [key] = redis.data
    snapshot = CatalogSnapshot.model_validate_json(redis.data[key])
    snapshot.fetched_at = time.time() - age
    redis.data[key] = snapshot.model_dump_json()
    app.down = True
    with caplog.at_level(logging.INFO, logger=StatusCache.__module__):
        await instance(app, redis).revoked()
    assert [r.levelno for r in caplog.records if "拉不到技能目录" in r.message] == [level]
