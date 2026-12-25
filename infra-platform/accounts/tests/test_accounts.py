from __future__ import annotations

import asyncio
import json
import re
from typing import Any

import asyncpg
import httpx
import pytest
from atlas_accounts.manager import RotationIncomplete
from atlas_accounts.scram import new_password, scram_verifier
from atlas_accounts.vault import (
    Credential,
    KubeVault,
    database_secret,
    migrate_secret,
    redis_secret,
)
from atlas_kube import KubeApi
from conftest import REDIS, World
from fake_pg import ADMIN, PUBLIC, READ_WRITE, Database
from redis.asyncio import Redis
from redis.exceptions import NoPermissionError

DENIED = asyncpg.InsufficientPrivilegeError


async def _apply(world: World) -> None:
    await world.redis.bootstrap()
    await world.manager.apply()


async def test_runtime_account_reads_and_writes_but_cannot_change_tables(world: World) -> None:
    await _apply(world)
    cluster, database = world.cluster, world.specs[world.a].database
    cluster.create_table(f"{world.a}_migrate", database, "note")
    owner = f"{world.a}_owner"
    assert cluster.databases[database].tables["public", "note"].owner == owner, (
        "表要归不能登录的属主，不归迁移账号"
    )
    assert not cluster.roles[owner].login

    app = world.vault.items[database_secret(world.a)].username
    assert world.rights(app, "note") == READ_WRITE
    assert cluster.member_of(app) == {app, f"{world.a}_app"}, "变不成属主"
    for role in (app, f"{world.a}_app"):
        assert not cluster.roles[role].special
    assert not [s for s in cluster.ran if re.match(r"GRANT (CREATE|ALL)\b", s)], "不给建表"


async def test_an_account_reaches_only_its_own_database(world: World) -> None:
    await _apply(world)
    for secret in (database_secret(world.b), migrate_secret(world.b)):
        with pytest.raises(DENIED):
            await world.login(world.vault.items[secret], world.a)


async def test_existing_database_is_taken_over(world: World) -> None:
    database = world.specs[world.a].database
    world.cluster.databases[database] = db = Database(ADMIN)
    db.schemas["export"] = ADMIN
    for schema, table in (("public", "item"), ("public", "calls"), ("export", "items")):
        world.cluster.create_table(ADMIN, database, table, schema)
    await _apply(world)
    assert any("不归" in line for line in world.said)
    owner = f"{world.a}_owner"
    assert db.owner == owner and db.schemas["export"] == owner
    assert {t.owner for t in db.tables.values()} == {owner}
    app = world.vault.items[database_secret(world.a)].username
    assert world.rights(app, "item") == world.rights(app, "calls") == READ_WRITE
    assert "OWNER" in world.rights(f"{world.a}_migrate", "item"), "迁移账号照常能改表"


async def test_reader_sees_the_export_views_and_nothing_else(world: World) -> None:
    await _apply(world)
    migrate, database = f"{world.a}_migrate", world.specs[world.a].database
    world.cluster.create_table(migrate, database, "person")
    for _ in range(2):
        world.cluster.create_table(migrate, database, "person", "export", drop=True)
    reader = Credential(f"export_{world.a}", new_password())
    await world.pg.enable(reader)
    await (await world.login(reader)).close()
    assert world.rights(reader.username, "person", "export") == {"SELECT"}
    assert world.rights(reader.username, "person") == set()
    assert world.cluster.roles[reader.username].settings == {"default_transaction_read_only": "on"}


async def test_applying_twice_changes_nothing(world: World) -> None:
    await _apply(world)
    writes, secrets = world.vault.writes, dict(world.vault.items)
    world.said.clear()
    await world.manager.apply()
    assert world.vault.writes == writes and world.vault.items == secrets
    assert not [line for line in world.said if "改正" in line]
    assert await world.manager.check() == []


async def test_drift_is_reported_and_corrected(world: World) -> None:
    await _apply(world)
    cluster = world.cluster
    role, database = f"{world.a}_app", world.specs[world.a].database
    cluster.create_table(f"{world.a}_migrate", database, "note")
    drifted = cluster.roles[f"{role}_a"]
    drifted.special.add("CREATEDB")
    drifted.limit = 99
    drifted.groups.add(f"{world.b}_owner")
    cluster.databases[database].connect.add(PUBLIC)
    cluster.databases[database].tables["public", "note"].rights[role].add("TRUNCATE")

    found = "\n".join(await world.manager.check())
    for part in ("特权", "连接上限是 99", "谁都能连", "权限多了"):
        assert part in found
    await world.manager.apply()
    assert await world.manager.check() == []
    assert drifted.groups == {role}


async def test_secret_wins_when_the_database_was_reinstalled(world: World) -> None:
    await _apply(world)
    world.cluster.roles[f"{world.a}_app_a"].verifier = scram_verifier("other")
    assert await world.manager.check() != []
    kept = world.vault.items[database_secret(world.a)]
    await world.manager.apply()
    assert world.vault.items[database_secret(world.a)] == kept
    await (await world.login(kept)).close()


async def test_rotation_never_breaks_a_running_connection(world: World) -> None:
    await _apply(world)
    old = world.vault.items[database_secret(world.a)]
    busy = await world.login(old)
    with pytest.raises(RotationIncomplete, match="还有连接没收掉"):
        await world.manager.rotate([world.a])
    new = world.vault.items[database_secret(world.a)]
    assert (old.username, new.username) == (f"{world.a}_app_a", f"{world.a}_app_b")
    assert await busy.fetchval("SELECT 1") == 1, "旧连接照常用完"
    await (await world.login(old)).close()
    await (await world.login(new)).close()

    with pytest.raises(RuntimeError, match="还没收尾"):
        await world.manager.rotate([world.a])

    await busy.close()
    await world.manager.apply()
    with pytest.raises(asyncpg.PostgresError):
        await world.login(old)
    await world.manager.rotate([world.a])
    assert world.vault.items[database_secret(world.a)].username == f"{world.a}_app_a"


async def test_only_one_job_changes_accounts_at_a_time(world: World) -> None:
    await _apply(world)
    async with world.pg.exclusive(lambda: None):
        waiting = asyncio.create_task(world.manager.apply())
        await asyncio.sleep(0.05)
        assert not waiting.done()
        assert world.said[-1] == "另一个账号任务正在改，等它改完"
    await waiting


async def test_redis_account_only_touches_its_own_keys(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    sent: list[tuple[str, ...]] = []
    run = world.redis._run

    async def record(*command: str) -> object:
        sent.append(command)
        return await run(*command)

    monkeypatch.setattr(world.redis, "_run", record)
    await _apply(world)
    login = world.vault.items[redis_secret(world.a)]
    redis = Redis.from_url(REDIS, username=login.username, password=login.password)
    mine = f"atlas:{world.a}:k"
    await redis.set(mine, "1", ex=30)
    assert await redis.get(mine) == b"1"
    await redis.publish(f"atlas:{world.a}:notice", "x")
    denied: list[Any] = [
        lambda: redis.get("atlas:other:k"),
        lambda: redis.publish("atlas:other:notice", "x"),
        lambda: redis.eval("return redis.call('GET', 'atlas:other:k')", 0),
    ]
    for call in denied:
        with pytest.raises(NoPermissionError):
            await call()
    await redis.aclose()
    rules = [r for r in next(c for c in sent if c[:3] == ("ACL", "SETUSER", world.a)) if "@" in r]
    assert rules == ["+@all", "-@dangerous", "-@admin"]
    assert any("-scan" in c for c in sent)


async def test_redis_rotation_retires_the_old_password_last(world: World) -> None:
    await _apply(world)
    old = world.vault.items[redis_secret(world.a)]
    await world.manager.rotate([world.a])
    new = world.vault.items[redis_secret(world.a)]
    assert new.username == old.username and new.password != old.password
    assert await world.redis.works(new)
    assert not await world.redis.works(old)


def test_verifier_matches_the_rfc_example() -> None:
    import base64

    salt = base64.b64decode("W22ZaJ0SNY7soEsUEjb6gQ==")
    got = scram_verifier("pencil", salt=salt)
    assert got.startswith("SCRAM-SHA-256$4096:W22ZaJ0SNY7soEsUEjb6gQ==$")
    assert got.endswith(
        "WG5d8oPm3OtcPnkdi4Uo7BkeZkBFzpcXkuLmtbsT4qY=:wfPLwcE6nTWhTAmQ7tl2KeoiWGPlZqQxSrmfPwDl2dU="
    )


async def test_vault_creates_then_replaces_the_secret() -> None:
    store: dict[str, Any] = {}

    def handle(request: httpx.Request) -> httpx.Response:
        name = request.url.path.rsplit("/", 1)[-1]
        if request.method == "GET":
            return httpx.Response(200, json=store[name]) if name in store else httpx.Response(404)
        body = json.loads(request.content)
        if request.method == "PUT" and name not in store:
            return httpx.Response(404)
        import base64

        data = {k: base64.b64encode(v.encode()).decode() for k, v in body["stringData"].items()}
        store[body["metadata"]["name"]] = {"data": data}
        return httpx.Response(200, json={})

    vault = KubeVault(
        KubeApi("https://k8s", transport=httpx.MockTransport(handle)).namespace("atlas-system")
    )
    assert await vault.read("atlas-db-x") is None
    for login in (Credential("x_app_a", "p1"), Credential("x_app_b", "p2")):
        await vault.write("atlas-db-x", login)
        assert await vault.read("atlas-db-x") == login
    assert "p2" not in repr(login)
