from __future__ import annotations

import contextlib
from collections.abc import AsyncIterator, Callable, Sequence
from typing import Any

import redis.asyncio as aioredis
from atlas_redislock import RedisLock
from redis.credentials import CredentialProvider
from redis.exceptions import ConnectionError as RedisConnectionError

from .client import RedisClient
from .config import RedisConfig
from .keyspace import KeySpace
from .middleware import (
    CircuitBreaker,
    GuardMiddleware,
    RedisMiddleware,
    ResilienceMiddleware,
    TelemetryMiddleware,
)
from .notices import NoticeBus
from .pubsub import PubSubHub
from .quota import AtomicQuota
from .scripts import ScriptRegistry
from .stream import StreamChannel

__all__ = ["FreshLogin", "RedisRuntime"]


class FreshLogin(CredentialProvider):
    def __init__(self, login: Callable[[], tuple[str, str] | None]) -> None:
        self._login = login

    def get_credentials(self) -> tuple[str, str]:
        try:
            return self._login() or ("", "")
        except OSError as exc:
            raise RedisConnectionError(f"读不到 Redis 的账号：{exc}") from exc


def _login_options(config: RedisConfig) -> dict[str, Any]:
    if config.login is None or config.login() is None:
        return {}
    return {"credential_provider": FreshLogin(config.login)}


def _build_client(
    config: RedisConfig, *, max_connections: int, socket_timeout: float | None
) -> aioredis.Redis:
    pool = aioredis.BlockingConnectionPool.from_url(
        config.url,
        max_connections=max_connections,
        timeout=config.pool_wait_timeout_s,
        decode_responses=config.decode_responses,
        socket_timeout=socket_timeout,
        socket_connect_timeout=config.command_connect_timeout_s,
        health_check_interval=config.health_check_interval_s,
        **_login_options(config),
    )
    return aioredis.Redis(connection_pool=pool)


def _pool_usage(raw_client: Any) -> dict[str, Any]:
    pool = getattr(raw_client, "connection_pool", None)
    if pool is None:
        return {}
    max_conns = getattr(pool, "max_connections", None)
    in_use = len(getattr(pool, "_in_use_connections", ()) or ())
    created = getattr(pool, "_created_connections", None)
    return {
        "max_connections": max_conns,
        "in_use": in_use,
        "created": created,
    }


class RedisRuntime:
    def __init__(
        self,
        config: RedisConfig,
        *,
        extra_middlewares: Sequence[RedisMiddleware] = (),
        enable_otel: bool = True,
        _commands_raw: Any | None = None,
        _blocking_raw: Any | None = None,
        _pubsub_factory: Callable[[], Any] | None = None,
    ) -> None:
        self.config = config
        self._owns_raw = _commands_raw is None and _blocking_raw is None

        self._commands_raw = _commands_raw or _build_client(
            config,
            max_connections=config.command_max_connections,
            socket_timeout=config.command_socket_timeout_s,
        )
        self._blocking_raw = _blocking_raw or _build_client(
            config,
            max_connections=config.blocking_max_connections,
            socket_timeout=config.blocking_socket_timeout_s,
        )

        self.guard = GuardMiddleware(
            forbid_dangerous=config.forbid_dangerous_commands,
            warn_bytes=config.large_payload_warn_bytes,
            max_bytes=config.large_payload_max_bytes,
        )
        self.telemetry = TelemetryMiddleware(
            slow_ms=config.slow_command_ms,
            enable_otel=enable_otel,
        )
        self.breaker = CircuitBreaker(
            service=config.service,
            failure_threshold=config.breaker_failure_threshold,
            recovery_s=config.breaker_recovery_s,
        )
        self.resilience = ResilienceMiddleware(self.breaker)

        command_mws: tuple[RedisMiddleware, ...] = (
            self.guard,
            self.telemetry,
            *extra_middlewares,
            self.resilience,
        )
        blocking_mws: tuple[RedisMiddleware, ...] = (self.guard, self.telemetry)

        self.commands = RedisClient(
            self._commands_raw, service=config.service, middlewares=command_mws
        )
        self.blocking = RedisClient(
            self._blocking_raw, service=config.service, middlewares=blocking_mws
        )
        self.scripts = ScriptRegistry(self.commands)

        self._pubsub_raw: aioredis.Redis | None = None

        def _default_pubsub_factory() -> Any:
            if self._pubsub_raw is None:
                self._pubsub_raw = aioredis.from_url(
                    config.url,
                    decode_responses=config.decode_responses,
                    socket_timeout=None,
                    socket_connect_timeout=config.command_connect_timeout_s,
                    health_check_interval=config.health_check_interval_s,
                    **_login_options(config),
                )
            return self._pubsub_raw.pubsub()

        self.pubsub = PubSubHub(
            commands=self.commands,
            pubsub_factory=_pubsub_factory or _default_pubsub_factory,
            backoff_min_s=config.pubsub_backoff_min_s,
            backoff_max_s=config.pubsub_backoff_max_s,
        )
        self.notices = NoticeBus(self.pubsub, queue_maxsize=config.pubsub_queue_maxsize)

    @contextlib.asynccontextmanager
    async def lifespan(self) -> AsyncIterator[RedisRuntime]:
        self.notices.start()
        try:
            yield self
        finally:
            await self.aclose()

    async def aclose(self) -> None:
        await self.notices.stop()
        if self._pubsub_raw is not None:
            with contextlib.suppress(Exception):
                await self._pubsub_raw.aclose()
            self._pubsub_raw = None
        if self._owns_raw:
            for client in (self._commands_raw, self._blocking_raw):
                with contextlib.suppress(Exception):
                    await client.aclose()
                pool = getattr(client, "connection_pool", None)
                if pool is not None:
                    with contextlib.suppress(Exception):
                        await pool.disconnect()

    async def ping(self) -> bool:
        try:
            return await self.commands.ping()
        except Exception:
            return False

    def pool_stats(self) -> dict[str, Any]:
        return {
            "service": self.config.service,
            "commands_pool": _pool_usage(self._commands_raw),
            "blocking_pool": _pool_usage(self._blocking_raw),
            "breaker_state": self.breaker.state,
            "telemetry": {
                "total_commands": self.telemetry.stats.total_commands,
                "errors": self.telemetry.stats.errors,
                "slow_commands": self.telemetry.stats.slow_commands,
                "degraded": self.telemetry.stats.degraded,
            },
            "pubsub": self.pubsub.stats(),
            "notices": self.notices.stats(),
        }

    def keyspace(self, domain: str, *, prefix: str = "atlas") -> KeySpace:
        return KeySpace(service=self.config.service, domain=domain, prefix=prefix)

    def lock(self, key: str, *, ttl_s: float = 30.0, owner: str | None = None) -> RedisLock:
        return RedisLock(self.commands, key, ttl_s=ttl_s, owner=owner)

    def stream(
        self,
        *,
        maxlen: int = 10_000,
        ttl_s: int = 86_400,
        seq_ttl_s: int = 30 * 86_400,
        page_size: int = 500,
    ) -> StreamChannel:
        return StreamChannel(
            commands=self.commands,
            blocking=self.blocking,
            scripts=self.scripts,
            maxlen=maxlen,
            ttl_s=ttl_s,
            seq_ttl_s=seq_ttl_s,
            page_size=page_size,
        )

    def quota(self, *, fail_open: bool = True) -> AtomicQuota:
        return AtomicQuota(commands=self.commands, scripts=self.scripts, fail_open=fail_open)
