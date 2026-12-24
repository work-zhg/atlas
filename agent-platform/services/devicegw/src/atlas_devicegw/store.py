"""Redis 里的两张表：在线表（PresenceTable）、会话登记（BindingStore）。

★ 多个网关实例共享；都带过期：实例崩溃时它写的在线条目自己消失，没人用的会话登记最终被清掉。
★ 丢了怎么补回来（Redis 主从切换可能丢掉最后一瞬间的写入）：在线条目由连着设备的那个实例在下一次
  心跳时补写；会话登记由 Agent 服务下一轮重新登记，当轮的代理调用回「令牌失效」。
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import asdict, dataclass, field, fields
from typing import Any, TypedDict, cast

from atlas_redis import RedisClient, ScriptRegistry

from .binding import SessionBinding

__all__ = ["BindingStore", "Presence", "PresenceRow", "PresenceTable"]

_SCRIPT_KEEP = "devicegw.presence.keep"
_SCRIPT_DROP = "devicegw.presence.drop_if_mine"

_PRESENCE = "devicegw:presence:{}"
_SESSION = "devicegw:session:{}"
_TOKEN = "devicegw:token:{}"
_DEVICE = "devicegw:device:{}"

#: 心跳：是这条连接写的就续期；条目没了、或是更早的一条连接写的，就（重新）写上自己。
#: 已经指向一条更新的连接 → 0：这条连接被取代了，谁先心跳都不会把新的盖回去
_KEEP = """
local v = redis.call('GET', KEYS[1])
if v then
  local now = cjson.decode(v)
  if now['link'] == ARGV[1] then
    redis.call('EXPIRE', KEYS[1], ARGV[2])
    return 1
  end
  if tonumber(now['connected_at']) > tonumber(ARGV[3]) then
    return 0
  end
end
redis.call('SET', KEYS[1], ARGV[4], 'EX', ARGV[2])
return 1
"""
#: 只删这条连接写的：设备换到别的实例重连后，旧实例的清理不能动新条目
_DROP_IF_MINE = """
local v = redis.call('GET', KEYS[1])
if v and cjson.decode(v)['link'] == ARGV[1] then
  return redis.call('DEL', KEYS[1])
end
return 0
"""


class PresenceRow(TypedDict):
    """在线表里一条的形状（也是交给 Agent 服务的形状）；字段说明见 Presence。"""

    device: str
    owner: str
    name: str
    instance: str
    link: str
    connected_at: float
    report: dict[str, Any]


@dataclass(frozen=True)
class Presence:
    """在线表里的一条。Agent 服务按 instance 直接连这个网关实例，网关实例之间不转发。"""

    device: str
    owner: str
    name: str
    #: 本实例的内部地址
    instance: str
    #: 哪一条连接写的：续期、删除都只认自己那条
    link: str
    connected_at: float
    #: 连接器连上时的报告（系统、版本、装了哪些 CLI、本机允许的目录、浏览器组件）。网关不解读，
    #: 原样给 Agent 服务
    report: dict[str, Any] = field(default_factory=dict)

    def to_json(self) -> PresenceRow:
        return cast(PresenceRow, asdict(self))

    @classmethod
    def of(cls, raw: dict[str, Any]) -> Presence:
        return cls(**{f.name: raw[f.name] for f in fields(cls)})


class PresenceTable:
    """设备 → Presence。"""

    def __init__(self, redis: Any, ttl_s: int, *, scripts: ScriptRegistry | None = None) -> None:
        self._redis = redis
        self._ttl = ttl_s
        if scripts is not None:
            self._scripts: ScriptRegistry | None = scripts
        elif isinstance(redis, RedisClient):
            self._scripts = ScriptRegistry(redis)
        else:
            self._scripts = None
        if self._scripts is not None:
            self._scripts.register(_SCRIPT_KEEP, _KEEP)
            self._scripts.register(_SCRIPT_DROP, _DROP_IF_MINE)

    async def put(self, presence: Presence) -> None:
        await self._redis.set(
            _PRESENCE.format(presence.device), json.dumps(presence.to_json()), ex=self._ttl
        )

    async def keep(self, presence: Presence) -> bool:
        """心跳：续期；登记丢了就补写。→ 假：这台设备已经有一条更新的连接（可能在别的实例上）。"""
        key = _PRESENCE.format(presence.device)
        connected_at = repr(float(presence.connected_at))
        args = (presence.link, self._ttl, connected_at, json.dumps(presence.to_json()))
        if self._scripts is not None:
            return bool(
                await self._scripts.run(
                    _SCRIPT_KEEP, keys=(key,), args=args, key_pattern="devicegw:presence:*"
                )
            )
        return bool(await self._redis.eval(_KEEP, 1, key, *args))

    async def get(self, device: str) -> Presence | None:
        return (await self.get_many([device])).get(device)

    async def get_many(self, devices: Sequence[str]) -> dict[str, Presence]:
        """一次查完；不在线的不在结果里。"""
        wanted = list(dict.fromkeys(devices))
        if not wanted:
            return {}
        found = await self._redis.mget([_PRESENCE.format(d) for d in wanted])
        return {
            d: Presence.of(json.loads(raw)) for d, raw in zip(wanted, found, strict=True) if raw
        }

    async def drop(self, device: str, link: str) -> None:
        key = _PRESENCE.format(device)
        if self._scripts is not None:
            await self._scripts.run(
                _SCRIPT_DROP,
                keys=(key,),
                args=(link,),
                key_pattern="devicegw:presence:*",
            )
            return
        await self._redis.eval(_DROP_IF_MINE, 1, key, link)


class BindingStore:
    """会话登记：按会话、按令牌摘要、按设备三个索引。"""

    def __init__(self, redis: Any, ttl_s: int) -> None:
        self._redis = redis
        self._ttl = ttl_s

    async def save(self, binding: SessionBinding) -> None:
        thread, device = binding.thread, binding.device
        async with self._redis.pipeline(transaction=True) as pipe:
            pipe.set(_SESSION.format(thread), json.dumps(binding.to_json()), ex=self._ttl)
            pipe.set(_TOKEN.format(binding.token.hash), thread, ex=self._ttl)
            pipe.sadd(_DEVICE.format(device), thread)
            pipe.expire(_DEVICE.format(device), self._ttl)
            await pipe.execute()

    async def by_thread(self, thread: str) -> SessionBinding | None:
        raw = await self._redis.get(_SESSION.format(thread))
        return SessionBinding.of(json.loads(raw)) if raw else None

    async def by_token(self, token_hash: str) -> SessionBinding | None:
        thread = await self._redis.get(_TOKEN.format(token_hash))
        if thread is None:
            return None
        binding = await self.by_thread(thread.decode() if isinstance(thread, bytes) else thread)
        # 令牌换过（会话被作废后重新登记）：旧令牌的索引指向的已不是它
        if binding is None or binding.token.hash != token_hash:
            return None
        return binding

    async def touch(self, binding: SessionBinding) -> None:
        async with self._redis.pipeline(transaction=False) as pipe:
            pipe.expire(_SESSION.format(binding.thread), self._ttl)
            pipe.expire(_TOKEN.format(binding.token.hash), self._ttl)
            await pipe.execute()

    async def threads_of(self, device: str) -> list[str]:
        members = await self._redis.smembers(_DEVICE.format(device))
        return sorted(m.decode() if isinstance(m, bytes) else m for m in members)

    async def delete(self, *threads: str) -> None:
        if not threads:
            return
        found = await self._redis.mget([_SESSION.format(t) for t in threads])
        bindings = [SessionBinding.of(json.loads(raw)) for raw in found if raw]
        if not bindings:
            return
        async with self._redis.pipeline(transaction=True) as pipe:
            for b in bindings:
                pipe.delete(_SESSION.format(b.thread), _TOKEN.format(b.token.hash))
                pipe.srem(_DEVICE.format(b.device), b.thread)
            await pipe.execute()
