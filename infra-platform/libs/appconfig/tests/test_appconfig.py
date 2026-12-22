"""应用配置库的行为测试（支线 C，c4-model/infra-platform/code-appconfig.html）。

用真数据库（DATABASE_URL，PG）：登记的 ON CONFLICT、CAS 的 UPDATE … WHERE version 都在 SQL 里，
假实现测不出来。每个用例用自己的 key 前缀，结束时删掉。

验收：两个人同时改同一个 key，后提交的拿到 409；登记时类型不一致，应用启动失败。
"""

from __future__ import annotations

import asyncio
import os
from collections.abc import AsyncIterator
from typing import Any
from uuid import UUID, uuid4

import httpx
import pytest
import sqlalchemy as sa
from atlas_appconfig import (
    AppConfig,
    ConfigKey,
    ConfigRoutes,
    ConfigScope,
    ScopeMismatch,
    TypeChanged,
    TypeMismatch,
    UnknownKey,
    ValueKind,
    ValueType,
    VersionConflict,
    upgrade,
)
from atlas_appconfig.db import config_table, revision_table
from fastapi import FastAPI, HTTPException, Request
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

DATABASE_URL = os.environ.get(
    "DATABASE_URL", "postgresql+asyncpg://atlas:atlas@localhost:5433/atlas"
)


# ──────────────────────────────────────────────── 类型（不连库）


@pytest.mark.parametrize(
    ("annotation", "kind", "element"),
    [
        (str, ValueKind.STRING, None),
        (int, ValueKind.INT, None),
        (float, ValueKind.FLOAT, None),
        (bool, ValueKind.BOOL, None),
        (list[str], ValueKind.LIST, ValueKind.STRING),
        (dict[str, int], ValueKind.MAP, ValueKind.INT),
    ],
)
def test_annotations_map_to_value_types(annotation: Any, kind: ValueKind, element: Any) -> None:
    assert ValueType.of(annotation) == ValueType(kind, element)


@pytest.mark.parametrize(
    "annotation", [list[list[str]], dict[int, str], int | None, tuple[int], dict[str, list[int]]]
)
def test_nested_or_odd_types_are_refused(annotation: Any) -> None:
    with pytest.raises(TypeError):
        ValueType.of(annotation)


def test_values_are_checked_strictly() -> None:
    assert ValueType.of(float).validate(3) == 3.0  # int 可以写进 float
    with pytest.raises(TypeMismatch):
        ValueType.of(int).validate(True)  # bool 不算 int
    with pytest.raises(TypeMismatch):
        ValueType.of(list[int]).validate([1, None])
    with pytest.raises(TypeMismatch):
        ValueType.of(dict[str, int]).validate({"a": "1"})
    with pytest.raises(TypeMismatch):
        ValueType.of(str).validate(1)


def test_keys_are_named_and_defaulted_by_code() -> None:
    with pytest.raises(ValueError, match="小写字母"):
        ConfigKey("Sandbox.Max", int, default=1)
    with pytest.raises(TypeMismatch):
        ConfigKey("a.b", int, default="1")


# ──────────────────────────────────────────────── 对着库


@pytest.fixture
async def sessions() -> AsyncIterator[async_sessionmaker[AsyncSession]]:
    engine = create_async_engine(DATABASE_URL)
    async with engine.begin() as conn:
        await conn.run_sync(upgrade)
    yield async_sessionmaker(engine, expire_on_commit=False)
    await engine.dispose()


@pytest.fixture
async def prefix(sessions: async_sessionmaker[AsyncSession]) -> AsyncIterator[str]:
    value = f"t{uuid4().hex[:8]}"
    yield value
    async with sessions() as s:
        ids = sa.select(config_table.c.config_uuid).where(config_table.c.key.like(f"{value}.%"))
        await s.execute(sa.delete(revision_table).where(revision_table.c.config_uuid.in_(ids)))
        await s.execute(sa.delete(config_table).where(config_table.c.key.like(f"{value}.%")))
        await s.commit()


async def test_register_creates_version_one_and_reads_fall_back_to_the_default(
    sessions: async_sessionmaker[AsyncSession], prefix: str
) -> None:
    quota = ConfigKey(f"{prefix}.quota", int, default=10, description="每人几个沙箱")
    images = ConfigKey(f"{prefix}.images", list[str], default=["a/"])
    config = AppConfig(sessions, [quota, images])
    await config.register()
    await config.register()  # 幂等
    assert await config.get(quota) == 10
    assert await config.get_many(quota, images) == (10, ["a/"])
    [entry, *_] = [e for e in await config.list() if e.key is quota]
    assert (entry.item.version, entry.item.value, entry.overridden) == (1, None, False)
    assert [r.version for r in await config.history(quota.name)] == [1]


async def test_concurrent_registration_from_several_instances_is_fine(
    sessions: async_sessionmaker[AsyncSession], prefix: str
) -> None:
    keys = [ConfigKey(f"{prefix}.k{i}", int, default=i) for i in range(5)]
    # ★ 声明顺序不同（滚动发布时新旧两版）也不会互相等成死锁
    orders = [keys, keys[::-1], keys[2:] + keys[:2], keys]
    await asyncio.gather(*(AppConfig(sessions, order).register() for order in orders))
    config = AppConfig(sessions, keys)
    assert len(await config.list()) == 5
    assert [len(await config.history(k.name)) for k in keys] == [1] * 5, "修订只记一条"


async def test_registration_does_not_query_per_key(
    sessions: async_sessionmaker[AsyncSession], prefix: str
) -> None:
    """★ 每个实例启动都要登记一百来个 key：语句条数和 key 的个数无关。"""
    keys = [ConfigKey(f"{prefix}.k{i:02}", int, default=i, description="旧") for i in range(30)]
    renamed = [ConfigKey(k.name, int, default=0, description="新") for k in keys]
    seen: list[str] = []
    engine = sessions.kw["bind"].sync_engine

    def count(conn: object, cursor: object, statement: str, *_: object) -> None:
        seen.append(statement)

    sa.event.listen(engine, "before_cursor_execute", count)
    try:
        for declared, most in ((keys, 4), (keys, 1), (renamed, 2)):
            seen.clear()
            await AppConfig(sessions, declared).register()
            assert len(seen) <= most, seen
    finally:
        sa.event.remove(engine, "before_cursor_execute", count)
    entry = await AppConfig(sessions, renamed).entry(renamed[7].name)
    assert (entry.item.description, entry.item.version) == ("新", 1)


async def test_a_changed_type_fails_registration(
    sessions: async_sessionmaker[AsyncSession], prefix: str
) -> None:
    """验收（C）：库里的类型和代码声明的不一致时抛 TypeChanged，应用启动失败。"""
    await AppConfig(sessions, [ConfigKey(f"{prefix}.x", int, default=1)]).register()
    with pytest.raises(TypeChanged, match="换一个 key 名"):
        await AppConfig(sessions, [ConfigKey(f"{prefix}.x", list[int], default=[])]).register()


async def test_set_bumps_the_version_and_none_restores_the_default(
    sessions: async_sessionmaker[AsyncSession], prefix: str
) -> None:
    quota = ConfigKey(f"{prefix}.quota", int, default=10)
    config = AppConfig(sessions, [quota])
    await config.register()
    entry = await config.set(quota.name, 3, expected_version=1, by="u-1", note="收紧")
    assert (entry.item.version, entry.effective) == (2, 3)
    assert await config.get(quota) == 3  # 不缓存：改了立刻读到
    with pytest.raises(TypeMismatch):
        await config.set(quota.name, "3", expected_version=2, by="u-1")
    await config.set(quota.name, None, expected_version=2, by="u-1")
    assert await config.get(quota) == 10
    history = await config.history(quota.name)
    assert [(r.version, r.value, r.changed_by) for r in history] == [
        (3, None, "u-1"),
        (2, 3, "u-1"),
        (1, None, "system"),
    ]


async def test_two_people_editing_at_once_one_gets_a_conflict(
    sessions: async_sessionmaker[AsyncSession], prefix: str
) -> None:
    """验收（C）：两个人同时改同一个 key，后提交的拿到版本冲突（接口上是 409）。"""
    key = ConfigKey(f"{prefix}.flag", bool, default=False)
    config = AppConfig(sessions, [key])
    await config.register()
    results = await asyncio.gather(
        config.set(key.name, True, expected_version=1, by="alice"),
        config.set(key.name, False, expected_version=1, by="bob"),
        return_exceptions=True,
    )
    assert sorted(type(r).__name__ for r in results) == ["ConfigEntry", "VersionConflict"]
    assert [r.version for r in await config.history(key.name)] == [2, 1]


async def test_rollback_writes_a_new_version(
    sessions: async_sessionmaker[AsyncSession], prefix: str
) -> None:
    key = ConfigKey(f"{prefix}.limits", dict[str, int], default={})
    config = AppConfig(sessions, [key])
    await config.register()
    await config.set(key.name, {"a": 1}, expected_version=1, by="u")
    await config.set(key.name, {"a": 2}, expected_version=2, by="u")
    entry = await config.rollback(key.name, 2, expected_version=3, by="u")
    assert (entry.item.version, entry.effective) == (4, {"a": 1})
    assert (await config.history(key.name))[0].note == "回滚到第 2 版"
    with pytest.raises(VersionConflict):
        await config.rollback(key.name, 1, expected_version=3, by="u")
    with pytest.raises(UnknownKey):
        await config.rollback(key.name, 99, expected_version=4, by="u")


async def test_a_database_failure_is_raised_not_hidden_behind_the_default(prefix: str) -> None:
    """退回默认值会让功能开关在数据库故障时悄悄翻转。"""
    engine = create_async_engine("postgresql+asyncpg://nobody:wrong@127.0.0.1:1/none")
    config = AppConfig(async_sessionmaker(engine), [ConfigKey(f"{prefix}.f", bool, default=True)])
    with pytest.raises(Exception):  # noqa: B017  —— 连不上库的异常类型由驱动决定
        await config.get(ConfigKey(f"{prefix}.f", bool, default=True))
    await engine.dispose()


# ──────────────────────────────────────────────── 管理接口


class Guard:
    def __init__(self, *, edit: bool) -> None:
        self._edit = edit

    async def view(self, request: Request) -> str:
        return "viewer"

    async def edit(self, request: Request) -> str:
        if not self._edit:
            raise HTTPException(403, "不能改配置")
        return "admin"


async def test_routes_list_edit_conflict_and_roll_back(
    sessions: async_sessionmaker[AsyncSession], prefix: str
) -> None:
    key = ConfigKey(f"{prefix}.quota", int, default=10, description="每人几个沙箱")
    config = AppConfig(sessions, [key])
    await config.register()
    app = FastAPI()
    app.include_router(ConfigRoutes(config, Guard(edit=True)).router)
    readonly = FastAPI()
    readonly.include_router(ConfigRoutes(config, Guard(edit=False)).router)
    async with (
        httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c,
        httpx.AsyncClient(transport=httpx.ASGITransport(app=readonly), base_url="http://t") as ro,
    ):
        listed = (await c.get("/configs")).json()
        mine = next(i for i in listed if i["key"] == key.name)
        assert mine | {"updated_at": None} == {
            "key": key.name,
            "type": "int",
            "scope": "system",
            "description": "每人几个沙箱",
            "default": 10,
            "value": None,
            "inherited": None,
            "effective": 10,
            "overridden": False,
            "restart": False,
            "version": 1,
            "updated_by": "system",
            "updated_at": None,
        }
        url = f"/configs/{key.name}"
        assert (await ro.put(url, json={"value": 3, "expected_version": 1})).status_code == 403
        r = await c.put(url, json={"value": 3, "expected_version": 1, "note": "收紧"})
        assert r.status_code == 200 and r.json()["effective"] == 3
        assert (await c.put(url, json={"value": 4, "expected_version": 1})).status_code == 409
        assert (await c.put(url, json={"value": "x", "expected_version": 2})).status_code == 422
        assert (await c.get("/configs/no.such")).status_code == 404
        r = await c.post(f"{url}/rollback", json={"to_version": 1, "expected_version": 2})
        assert r.status_code == 200 and r.json()["effective"] == 10
        revisions = (await c.get(f"{url}/revisions")).json()
        assert [(v["version"], v["changed_by"]) for v in revisions] == [
            (3, "admin"),
            (2, "admin"),
            (1, "system"),
        ]


# ──────────────────────────────────────────────── 租户设置

T1 = uuid4()
T2 = uuid4()


async def test_tenant_settings_fall_back_to_system_value_then_default(
    sessions: async_sessionmaker[AsyncSession], prefix: str
) -> None:
    """租户设置按「本租户的值 → 系统值 → 代码默认值」取；运营中心改系统值，没改过的租户跟着变。"""
    per_person = ConfigKey(f"{prefix}.runs", int, default=3, scope=ConfigScope.TENANT)
    images = ConfigKey(f"{prefix}.images", list[str], default=["a/"])
    config = AppConfig(sessions, [per_person, images])
    await config.register()
    assert await config.get(per_person, tenant_uuid=T1) == 3
    await config.set(per_person.name, 5, expected_version=1, by="ops")  # 系统值
    assert await config.get(per_person, tenant_uuid=T1) == 5
    entry = await config.set(per_person.name, 2, tenant_uuid=T1, expected_version=0, by="admin")
    assert (entry.item.version, entry.effective, entry.inherited.value) == (1, 2, 5)
    assert await config.get(per_person, tenant_uuid=T1) == 2
    assert await config.get(per_person, tenant_uuid=T2) == 5  # 别的租户不受影响
    # 系统参数不看租户；混在一起一次取
    assert await config.get_many(per_person, images, tenant_uuid=T1) == (2, ["a/"])
    await config.set(per_person.name, None, tenant_uuid=T1, expected_version=1, by="admin")
    assert await config.get(per_person, tenant_uuid=T1) == 5  # 恢复默认 = 跟着系统值
    assert [r.version for r in await config.history(per_person.name, tenant_uuid=T1)] == [2, 1]
    assert [r.version for r in await config.history(per_person.name)] == [2, 1]


async def test_scope_and_tenant_must_match(
    sessions: async_sessionmaker[AsyncSession], prefix: str
) -> None:
    per_person = ConfigKey(f"{prefix}.runs", int, default=3, scope=ConfigScope.TENANT)
    images = ConfigKey(f"{prefix}.images", list[str], default=[])
    config = AppConfig(sessions, [per_person, images])
    await config.register()
    with pytest.raises(ScopeMismatch, match="要给出租户"):
        await config.get(per_person)
    with pytest.raises(ScopeMismatch, match="系统参数"):
        await config.set(images.name, ["x/"], tenant_uuid=T1, expected_version=1, by="admin")


async def test_first_write_of_a_tenant_value_conflicts_when_two_people_do_it(
    sessions: async_sessionmaker[AsyncSession], prefix: str
) -> None:
    key = ConfigKey(f"{prefix}.agent", str, default="", scope=ConfigScope.TENANT)
    config = AppConfig(sessions, [key])
    await config.register()
    results = await asyncio.gather(
        config.set(key.name, "a", tenant_uuid=T1, expected_version=0, by="alice"),
        config.set(key.name, "b", tenant_uuid=T1, expected_version=0, by="bob"),
        return_exceptions=True,
    )
    assert sorted(type(r).__name__ for r in results) == ["ConfigEntry", "VersionConflict"]


async def test_a_changed_scope_fails_registration(
    sessions: async_sessionmaker[AsyncSession], prefix: str
) -> None:
    await AppConfig(sessions, [ConfigKey(f"{prefix}.x", int, default=1)]).register()
    with pytest.raises(TypeChanged, match="作用域"):
        await AppConfig(
            sessions, [ConfigKey(f"{prefix}.x", int, default=1, scope=ConfigScope.TENANT)]
        ).register()


class TenantGuard(Guard):
    def __init__(self, tenant: UUID) -> None:
        super().__init__(edit=True)
        self._tenant = tenant

    async def tenant(self, request: Request) -> UUID:
        return self._tenant


async def test_tenant_routes_show_only_tenant_settings_of_that_tenant(
    sessions: async_sessionmaker[AsyncSession], prefix: str
) -> None:
    per_person = ConfigKey(f"{prefix}.runs", int, default=3, scope=ConfigScope.TENANT)
    images = ConfigKey(f"{prefix}.images", list[str], default=[])
    config = AppConfig(sessions, [per_person, images])
    await config.register()
    await config.set(per_person.name, 5, expected_version=1, by="ops")
    with pytest.raises(TypeError, match="TenantConfigGuard"):
        ConfigRoutes(config, Guard(edit=True), scope=ConfigScope.TENANT)
    app = FastAPI()
    app.include_router(
        ConfigRoutes(config, TenantGuard(T1), scope=ConfigScope.TENANT, prefix="/t").router
    )
    app.include_router(ConfigRoutes(config, Guard(edit=True), prefix="/s").router)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
        mine = [i for i in (await c.get("/t")).json() if i["key"].startswith(prefix)]
        assert [(i["key"], i["version"], i["inherited"], i["effective"]) for i in mine] == [
            (per_person.name, 0, 5, 5)
        ]
        r = await c.put(f"/t/{per_person.name}", json={"value": 1, "expected_version": 0})
        assert r.status_code == 200 and r.json()["effective"] == 1
        r = await c.put(f"/t/{images.name}", json={"value": [], "expected_version": 1})
        assert r.status_code == 422  # 系统参数不在租户设置里
        system = [i for i in (await c.get("/s")).json() if i["key"].startswith(prefix)]
        assert {i["key"]: (i["scope"], i["effective"]) for i in system} == {
            per_person.name: ("tenant", 5),
            images.name: ("system", []),
        }


# ──────────────────────────────────────────────── 服务设置里的参数（live.py）


def _settings_cls(prefix: str) -> type:
    from typing import Literal

    from atlas_appconfig import AppSettings, param
    from pydantic import SecretStr
    from pydantic_settings import SettingsConfigDict

    class Settings(AppSettings):
        model_config = SettingsConfigDict(env_prefix="LIVE_TEST_", extra="ignore")

        database_url: str = "x"
        secret: SecretStr = SecretStr("")
        limit: int = param(32, name=f"{prefix}.limit", description="上限", ge=1)
        mode: Literal["a", "b"] = param("a", name=f"{prefix}.mode", description="模式")
        pool: int = param(5, name=f"{prefix}.pool", description="连接池", restart=True)

    return Settings


def test_params_are_not_read_from_the_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """param 字段不从环境变量读（运维只管部署配置），部署配置照常读。"""
    monkeypatch.setenv("LIVE_TEST_LIMIT", "7")
    monkeypatch.setenv("LIVE_TEST_DATABASE_URL", "postgres://db")
    settings = _settings_cls("p")()
    assert settings.limit == 32  # type: ignore[attr-defined]
    assert settings.database_url == "postgres://db"  # type: ignore[attr-defined]


async def test_live_params_follow_changes_and_validate(
    sessions: async_sessionmaker[AsyncSession], prefix: str
) -> None:
    from atlas_appconfig import LiveParams, param_keys

    cls = _settings_cls(prefix)
    settings = cls()
    config = AppConfig(sessions, param_keys(cls))
    await config.register()
    [limit] = [e for e in await config.list() if e.key.name == f"{prefix}.limit"]
    assert limit.key.description == "上限" and limit.effective == 32
    await config.set(f"{prefix}.limit", 64, expected_version=1, by="ops")
    await config.set(f"{prefix}.pool", 9, expected_version=1, by="ops")
    live = LiveParams(settings, config, poll_s=0)
    await live.start()
    assert (settings.limit, settings.pool) == (64, 9)
    # 字段上的约束、Literal 在保存时就查
    with pytest.raises(TypeMismatch, match="不合规"):
        await config.set(f"{prefix}.limit", 0, expected_version=2, by="ops")
    with pytest.raises(TypeMismatch, match="不合规"):
        await config.set(f"{prefix}.mode", "c", expected_version=1, by="ops")
    # 改了：下一次看一眼就是新值；启动时就用掉的参数要重启
    await config.set(f"{prefix}.limit", 128, expected_version=2, by="ops")
    await config.set(f"{prefix}.pool", 20, expected_version=2, by="ops")
    assert await live.refresh() is True
    assert (settings.limit, settings.pool) == (128, 9)
    assert await live.refresh() is False
    # 恢复默认：回到代码里的默认值
    await config.set(f"{prefix}.limit", None, expected_version=3, by="ops")
    await live.refresh()
    assert settings.limit == 32


async def test_seed_writes_only_what_nobody_changed_yet(
    sessions: async_sessionmaker[AsyncSession], prefix: str
) -> None:
    """部署时的初始值只写一次：运营在运营中心改过的，再部署也不覆盖。"""
    url = ConfigKey(f"{prefix}.url", str, default="")
    limit = ConfigKey(f"{prefix}.limit", int, default=1)
    config = AppConfig(sessions, [url, limit])
    await config.register()
    assert await config.seed({url.name: "http://a", limit.name: 5}) == [url.name, limit.name]
    await config.set(limit.name, 9, expected_version=2, by="ops")
    assert await config.seed({url.name: "http://b", limit.name: 5}) == []
    assert await config.get_many(url, limit) == ("http://a", 9)
    assert [r.value for r in await config.history(url.name)] == ["http://a", None]
    with pytest.raises(UnknownKey):
        await config.seed({f"{prefix}.missing": 1})
    # 几个实例同时写：只写一次
    config = AppConfig(sessions, [ConfigKey(f"{prefix}.n{i}", int, default=0) for i in range(3)])
    await config.register()
    values = {f"{prefix}.n{i}": i for i in range(3)}
    wrote = await asyncio.gather(*(config.seed(values) for _ in range(4)))
    assert sorted(map(len, wrote)) == [0, 0, 0, 3]
