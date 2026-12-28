from __future__ import annotations

import secrets
from typing import Any

import pytest
from atlas_redis import CommandForbidden, RedisConfig, RedisRuntime
from redis.asyncio import Redis
from redis.exceptions import ConnectionError as RedisConnectionError


class _LockFakeRaw:
    def __init__(self) -> None:
        self.kv: dict[str, str] = {}
        self.closed = False

    async def ping(self) -> bool:
        return True

    async def set(self, key: str, value: str, *, nx: bool = False, px: int | None = None) -> bool:
        if nx and key in self.kv:
            return False
        self.kv[key] = value
        return True

    async def eval(self, script: str, _numkeys: int, key: str, owner: str, *_rest: Any) -> int:
        if "del" in script:
            if self.kv.get(key) == owner:
                del self.kv[key]
                return 1
            return 0
        if "pexpire" in script:
            return 1 if self.kv.get(key) == owner else 0
        return 0

    async def aclose(self) -> None:
        self.closed = True


async def test_runtime_wires_bulkhead_pools_and_distributed_lock() -> None:
    cfg = RedisConfig(
        url="redis://unit-test.invalid:6379/15",
        service="agent",
        command_socket_timeout_s=1.5,
        command_max_connections=64,
        blocking_max_connections=128,
    )
    raw_cmd = _LockFakeRaw()
    raw_blk = _LockFakeRaw()
    rt = RedisRuntime(
        cfg,
        enable_otel=False,
        _commands_raw=raw_cmd,
        _blocking_raw=raw_blk,
        _pubsub_factory=lambda: None,
    )

    async with rt.lifespan():
        assert await rt.ping() is True

        lock_key = rt.keyspace("lock").key("doc-1")
        lock = rt.lock(lock_key, ttl_s=10.0)
        async with lock.hold():
            assert raw_cmd.kv[lock_key] == lock.owner
        assert lock_key not in raw_cmd.kv

        with pytest.raises(CommandForbidden):
            await rt.commands.execute("KEYS", "*")

        stats = rt.pool_stats()
        assert stats["service"] == "agent"
        assert stats["breaker_state"] == "closed"
        assert stats["telemetry"]["total_commands"] >= 3


def test_real_pool_timeouts_are_physically_isolated() -> None:
    cfg = RedisConfig(
        url="redis://unit-test.invalid:6379/15",
        service="modelgw",
        command_socket_timeout_s=2.0,
        command_max_connections=50,
        blocking_max_connections=120,
    )
    rt = RedisRuntime(cfg, enable_otel=False)
    cmd_pool = rt.commands.raw.connection_pool
    blk_pool = rt.blocking.raw.connection_pool

    assert cmd_pool is not blk_pool
    assert cmd_pool.max_connections == 50
    assert blk_pool.max_connections == 120
    assert cmd_pool.connection_kwargs["socket_timeout"] == 2.0
    assert blk_pool.connection_kwargs["socket_timeout"] is None


async def test_every_new_connection_asks_for_the_current_password() -> None:
    admin = Redis.from_url("redis://localhost:6380/15")
    name = f"login-test-{secrets.token_hex(4)}"
    current = [(name, "p1")]
    config = RedisConfig(url="redis://localhost:6380/15", service="demo", login=lambda: current[0])
    runtime = RedisRuntime(config, enable_otel=False)
    who = ("ACL", "WHOAMI")
    try:
        await admin.execute_command("ACL", "SETUSER", name, "on", "+@all", "allkeys", ">p1", ">p2")
        assert await runtime.commands.raw.execute_command(*who) == name
        await admin.execute_command("ACL", "SETUSER", name, "<p1")
        current[0] = (name, "p2")
        await runtime.commands.raw.connection_pool.disconnect()
        assert await runtime.commands.raw.execute_command(*who) == name
        assert await runtime.blocking.raw.execute_command(*who) == name
    finally:
        await runtime.commands.raw.aclose()
        await runtime.blocking.raw.aclose()
        await admin.execute_command("ACL", "DELUSER", name)
        await admin.aclose()


def test_without_an_account_the_address_is_used_as_is() -> None:
    config = RedisConfig(url="redis://u:p@localhost:6380/15", service="demo", login=lambda: None)
    pool = RedisRuntime(config, enable_otel=False).commands.raw.connection_pool
    assert pool.connection_kwargs["username"] == "u"
    assert "credential_provider" not in pool.connection_kwargs


async def test_a_password_that_cannot_be_read_once_does_not_spoil_the_connection() -> None:
    admin = Redis.from_url("redis://localhost:6380/15")
    name = f"login-test-{secrets.token_hex(4)}"
    failures: list[OSError] = []

    def login() -> tuple[str, str]:
        if failures:
            raise failures.pop()
        return name, "p1"

    config = RedisConfig(url="redis://localhost:6380/15", service="demo", login=login)
    runtime = RedisRuntime(config, enable_otel=False)
    try:
        await admin.execute_command("ACL", "SETUSER", name, "on", "+@all", "allkeys", ">p1")
        failures.append(OSError(24, "Too many open files"))
        with pytest.raises(RedisConnectionError):
            await runtime.commands.raw.execute_command("ACL", "WHOAMI")
        for _ in range(3):
            assert await runtime.commands.raw.execute_command("ACL", "WHOAMI") == name
    finally:
        await runtime.commands.raw.aclose()
        await admin.execute_command("ACL", "DELUSER", name)
        await admin.aclose()
