"""Redis 客户端的唯一构造点（接入 atlas_redis 中间件底座）。

★ 按用途分三份，可以各放一个实例（config.py）；没单独配地址的和 redis_url 共用同一套连接池：

    events    REDIS_EVENTS_URL   会话事件流、序号、取消标记、会话锁、幂等键。只有事件中继
                                 （stream/relay.py）用：别处要经 EventRelay，不能直接拿
    notices   REDIS_NOTICES_URL  跨副本通知（notices.py 登记了哪几种）
    其余      REDIS_URL          选主、预览令牌、配对码、沙箱的锁和登记、MCP 目录缓存……

★ 同一条 Lua、同一个 pipeline 里的键都在同一份里，拆开不破坏原子性；三份之间没有要一起成功的写。
★ 切换实例要所有副本一起重启：新旧副本连着不同实例时，互相看不到事件、取消和会话锁。换过去之后
  序号按库里的水位接着发，已归档的事件从库里读；切换那一刻还没归档的事件会丢，所以先停机交接。

★ 每一份底层都是 infra-platform/libs/redis::RedisRuntime，短命令池（2s 超时 + 中间件链）和
  阻塞读池（专供 XREAD BLOCK）分开。
★ 低频专用连接（退役沙箱清理、浏览器画面等）仍可走 make_redis(settings) 并自行 aclose()。
"""

from __future__ import annotations

import asyncio
from functools import lru_cache
from typing import Any

import redis.asyncio as aioredis
from atlas_notices import Notices
from atlas_redis import FreshLogin, RedisClient, RedisConfig, RedisRuntime, ScriptRegistry

from .config import Settings, get_settings

#: 独立专用连接的参数（保持 socket_timeout=None 给长监听与阻塞清理）
_CONNECTION: dict[str, Any] = {
    "decode_responses": True,
    "socket_timeout": None,
    "socket_connect_timeout": 5,
    "health_check_interval": 30,
}


def make_redis(settings: Settings) -> aioredis.Redis:
    """一个专用的客户端，用完由调用方 aclose()。

    只给低频、或者要独占一条连接的地方（退役沙箱、浏览器画面这类）。
    高频的用 RedisComponent（底层为 atlas_redis.RedisRuntime）的共享连接池。
    """
    login: dict[str, Any] = {}
    if settings.redis_login() is not None:
        login["credential_provider"] = FreshLogin(settings.redis_login)
    return aioredis.from_url(settings.redis_url, **_CONNECTION, **login)


class RedisComponent:
    """进程级的 Redis 门面：三份用途各一个 RedisRuntime，地址相同的共用一个。

    commands       其余用途的短命令（RedisClient，2s 超时 + 拦截链）
    events         事件中继的短命令：发布事件、分配序号、锁、取消位
    event_streams  事件中继的阻塞读（socket_timeout=None）：会话事件流 XREAD BLOCK
    notices        跨副本通知（notices.py）
    scripts        其余用途的 Lua 脚本注册表（EVALSHA）
    """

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
                        blocking_max_connections=settings.sse_max_connections + 16,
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
        """进程退出时关（lifespan 结束）。一个实例关不掉不影响关其余的。"""
        results = await asyncio.gather(
            *(rt.aclose() for rt in self._runtimes.values()), return_exceptions=True
        )
        for error in results:
            if isinstance(error, Exception):
                raise error


@lru_cache
def get_redis_component() -> RedisComponent:
    return RedisComponent(get_settings())


def shared_redis() -> Any:
    """共享的短命令客户端（RedisComponent.commands），事件中继以外的用途。★ 不要 aclose。"""
    return get_redis_component().commands


def shared_events_redis() -> Any:
    """事件中继的短命令客户端：只用来建 EventRelay。★ 不要 aclose。"""
    return get_redis_component().events


def shared_notices() -> Notices:
    """进程级的跨副本通知。★ 不要 stop，由 lifespan 统一停。"""
    return get_redis_component().notices


def shared_scripts() -> ScriptRegistry:
    """共享的 Lua 脚本注册表（EVALSHA）。"""
    return get_redis_component().scripts
