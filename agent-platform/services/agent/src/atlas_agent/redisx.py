from __future__ import annotations

import asyncio
from functools import lru_cache
from typing import Any

import redis.asyncio as aioredis
from atlas_notices import Notices
from atlas_redis import FreshLogin, RedisClient, RedisConfig, RedisRuntime, ScriptRegistry

from .settings import Settings, get_settings

BOT_NEWS_CONNECTIONS = 64

_CONNECTION: dict[str, Any] = {
    "decode_responses": True,
    "socket_timeout": None,
    "socket_connect_timeout": 5,
    "health_check_interval": 30,
}


def make_redis(settings: Settings) -> aioredis.Redis:
    login: dict[str, Any] = {}
    if settings.redis_login() is not None:
        login["credential_provider"] = FreshLogin(settings.redis_login)
    return aioredis.from_url(settings.redis_url, **_CONNECTION, **login)


class RedisComponent:
    def __init__(self, settings: Settings) -> None:
        self._runtimes: dict[str, RedisRuntime] = {}

        def runtime(url: str | None) -> RedisRuntime:
            url = url or settings.redis_url
            if url not in self._runtimes:
                self._runtimes[url] = RedisRuntime(
                    RedisConfig(
                        url=url,
                        service="agent",
                        login=settings.redis_login,
                        command_max_connections=settings.redis_max_connections,
                        blocking_max_connections=settings.sse_max_connections
                        + BOT_NEWS_CONNECTIONS
                        + 16,
                        pool_wait_timeout_s=settings.redis_pool_timeout_s,
                    )
                )
            return self._runtimes[url]

        self.runtime = runtime(None)
        self.commands: RedisClient = self.runtime.commands
        self.scripts: ScriptRegistry = self.runtime.scripts
        events = runtime(settings.redis_events_url)
        self.events: RedisClient = events.commands
        self.event_streams: RedisClient = events.blocking
        self.notices = Notices(runtime(settings.redis_notices_url).notices)

    async def aclose(self) -> None:
        results = await asyncio.gather(
            *(rt.aclose() for rt in self._runtimes.values()), return_exceptions=True
        )
        for error in results:
            if isinstance(error, Exception):
                raise error


@lru_cache
def get_redis_component() -> RedisComponent:
    return RedisComponent(get_settings())


def shared_redis() -> RedisClient:
    return get_redis_component().commands


def shared_events_redis() -> RedisClient:
    return get_redis_component().events


def shared_notices() -> Notices:
    return get_redis_component().notices


def shared_scripts() -> ScriptRegistry:
    return get_redis_component().scripts
