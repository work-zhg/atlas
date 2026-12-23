from __future__ import annotations

import asyncio
import json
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
from redis.asyncio import Redis
from redis.exceptions import NoPermissionError, ResponseError

DENIED = asyncpg.InsufficientPrivilegeError


async def _apply(world: World) -> None:
    await world.redis.bootstrap()
    await world.manager.apply()


async def test_runtime_account_reads_and_writes_but_cannot_change_tables(world: World) -> None:
    await _apply(world)
    migrate = await world.login(world.vault.items[migrate_secret(world.a)])
    await migrate.execute("CREATE TABLE note (id serial PRIMARY KEY, body text)")
    owner = await migrate.fetchval("SELECT tableowner FROM pg_tables WHERE tablename = 'note'")
    assert owner == f"{world.a}_owner", "表要归不能登录的属主，不归迁移账号"

    app = await world.login(world.vault.items[database_secret(world.a)])
    await app.execute("INSERT INTO note (body) VALUES ('x')")
    await app.execute("UPDATE note SET body = 'y'")
    assert await app.fetchval("SELECT body FROM note") == "y"
    await app.execute("DELETE FROM note")
    for sql in (
        "DROP TABLE note",
        "TRUNCATE note",
        "ALTER TABLE note ADD COLUMN z int",
        "CREATE TABLE other (id int)",
        "CREATE SCHEMA sneaky",
        f"SET ROLE {world.a}_owner",
    ):
        with pytest.raises(DENIED):
            await app.execute(sql)
    await migrate.close()
    await app.close()


async def test_an_account_reaches_only_its_own_database(world: World) -> None:
    await _apply(world)
    for secret in (database_secret(world.b), migrate_secret(world.b)):
        with pytest.raises(DENIED):
            await world.login(world.vault.items[secret], world.a)


async def test_existing_database_is_taken_over(world: World) -> None:
    """已经在跑的库：表都是管理员账号建的。接管以后归属主，运行账号照常能用。"""
    admin = await world.admin()
    database = world.specs[world.a].database
    await admin.execute(f'CREATE DATABASE "{database}"')
    await admin.close()
    old = await world.admin(database)
    await old.execute(
        """
        CREATE TYPE mood AS ENUM ('ok');
        CREATE TABLE item (id serial PRIMARY KEY, m mood);
        CREATE SEQUENCE loose;
        CREATE TABLE calls (at date NOT NULL) PARTITION BY RANGE (at);
        CREATE TABLE calls_1 PARTITION OF calls FOR VALUES FROM ('2026-01-01') TO ('2026-02-01');
        CREATE FUNCTION one() RETURNS int LANGUAGE sql AS 'SELECT 1';
        CREATE SCHEMA export;
        CREATE VIEW export.items AS SELECT id FROM item;
        INSERT INTO item (m) VALUES ('ok');
        """
    )
    await _apply(world)
    assert any("不归" in line for line in world.said)
    foreign = await old.fetchval(
        "SELECT count(*) FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
        "WHERE n.nspname IN ('public', 'export') AND pg_get_userbyid(c.relowner) <> $1",
        f"{world.a}_owner",
    )
    assert foreign == 0
    app = await world.login(world.vault.items[database_secret(world.a)])
    await app.execute("INSERT INTO item (m) VALUES ('ok')")
    await app.execute("INSERT INTO calls VALUES ('2026-01-05')")
    assert await app.fetchval("SELECT nextval('loose') + one()") == 2
    migrate = await world.login(world.vault.items[migrate_secret(world.a)])
    await migrate.execute("ALTER TABLE item ADD COLUMN n int; ALTER TYPE mood ADD VALUE 'bad'")
    for conn in (app, migrate, old):
        await conn.close()


async def test_reader_sees_the_export_views_and_nothing_else(world: World) -> None:
    await _apply(world)
    migrate = await world.login(world.vault.items[migrate_secret(world.a)])
    await migrate.execute("CREATE TABLE person (id int, phone text)")
    # 导出视图每次迁移都撤掉重建：重建后不用再授权
    for _ in range(2):
        await migrate.execute(
            "DROP VIEW IF EXISTS export.person; CREATE VIEW export.person AS SELECT id FROM person"
        )
    reader = Credential(f"export_{world.a}", new_password())
    await world.pg.enable(reader)
    conn = await world.login(reader)
    assert await conn.fetch("SELECT * FROM export.person") == []
    with pytest.raises(DENIED):
        await conn.fetch("SELECT * FROM public.person")
    await conn.close()
    await migrate.close()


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
    migrate = await world.login(world.vault.items[migrate_secret(world.a)])
    await migrate.execute("CREATE TABLE note (id int)")
    await migrate.close()
    role, database = f"{world.a}_app", world.specs[world.a].database
    admin = await world.admin()
    await admin.execute(f'ALTER ROLE "{role}_a" CREATEDB CONNECTION LIMIT 99')
    await admin.execute(f'GRANT "{world.b}_owner" TO "{role}_a"')
    await admin.execute(f'GRANT CONNECT ON DATABASE "{database}" TO PUBLIC')
    await admin.close()
    inside = await world.admin(database)
    await inside.execute(f'GRANT TRUNCATE ON note TO "{role}"')
    await inside.close()

    found = "\n".join(await world.manager.check())
    for part in ("特权", "连接上限是 99", "谁都能连", "权限多了"):
        assert part in found
    await world.manager.apply()
    assert await world.manager.check() == []
    admin = await world.admin()
    groups = await admin.fetchval(
        "SELECT array_agg(g.rolname) FROM pg_auth_members x JOIN pg_roles g ON g.oid = x.roleid "
        "JOIN pg_roles m ON m.oid = x.member WHERE m.rolname = $1",
        f"{role}_a",
    )
    assert groups == [role]
    await admin.close()


async def test_secret_wins_when_the_database_was_reinstalled(world: World) -> None:
    await _apply(world)
    admin = await world.admin()
    await admin.execute(f"ALTER ROLE \"{world.a}_app_a\" PASSWORD 'other'")
    await admin.close()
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
    await (await world.login(old)).close()  # 还没停用：文件没来得及换的副本照样连得上
    await (await world.login(new)).close()

    with pytest.raises(RuntimeError, match="还没收尾"):
        await world.manager.rotate([world.a])

    await busy.close()
    await world.manager.apply()  # 旧账号的连接归零以后，重跑一次就收尾
    with pytest.raises(asyncpg.PostgresError):
        await world.login(old)
    await world.manager.rotate([world.a])
    assert world.vault.items[database_secret(world.a)].username == f"{world.a}_app_a"


async def test_only_one_job_changes_accounts_at_a_time(world: World) -> None:
    """部署时的核对赶上换口令：等它换完，不会把刚启用的账号当成闲着的停掉。"""
    await _apply(world)
    async with world.pg.exclusive(lambda: None):
        waiting = asyncio.create_task(world.manager.apply())
        await asyncio.sleep(0.3)
        assert not waiting.done()
        assert world.said[-1] == "另一个账号任务正在改，等它改完"
    await waiting


async def test_redis_account_only_touches_its_own_keys(world: World) -> None:
    await _apply(world)
    login = world.vault.items[redis_secret(world.a)]
    redis = Redis.from_url(REDIS, username=login.username, password=login.password)
    mine = f"atlas:{world.a}:k"
    await redis.set(mine, "1", ex=30)
    assert await redis.get(mine) == b"1"
    await redis.publish(f"atlas:{world.a}:notice", "x")
    assert await redis.eval("return redis.call('GET', KEYS[1])", 1, mine) == b"1"
    denied: list[Any] = [
        lambda: redis.get("atlas:other:k"),
        lambda: redis.publish("atlas:other:notice", "x"),
        lambda: redis.keys("*"),
        lambda: redis.scan(),
        lambda: redis.flushdb(),
        lambda: redis.config_get("*"),
        lambda: redis.execute_command("ACL", "LIST"),
    ]
    for call in denied:
        with pytest.raises(NoPermissionError):
            await call()
    # 脚本里也越不过去
    with pytest.raises(ResponseError):
        await redis.eval("return redis.call('GET', 'atlas:other:k')", 0)
    await redis.delete(mine)
    await redis.aclose()


async def test_redis_rotation_retires_the_old_password_last(world: World) -> None:
    await _apply(world)
    old = world.vault.items[redis_secret(world.a)]
    await world.manager.rotate([world.a])
    new = world.vault.items[redis_secret(world.a)]
    assert new.username == old.username and new.password != old.password
    assert await world.redis.works(new)
    assert not await world.redis.works(old)


def test_verifier_matches_the_rfc_example() -> None:
    """RFC 7677 第 3 节的例子（口令 pencil）。"""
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
