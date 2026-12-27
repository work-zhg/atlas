from __future__ import annotations

import logging
from collections.abc import AsyncIterator, Iterable, Mapping
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from atlas_engine.contracts.events import TERMINAL_EVENTS, EventType, TraceEvent
from atlas_redis import RedisClient, ScriptRegistry
from atlas_redislock import RedisLock

logger = logging.getLogger(__name__)

_TERMINAL_VALUES = {e.value for e in TERMINAL_EVENTS}


def thread_stream_key(thread_id: UUID) -> str:
    return f"thread:events:{thread_id}"


def thread_seq_key(thread_id: UUID) -> str:
    return f"thread:seq:{thread_id}"


def cancel_key(run_id: UUID) -> str:
    return f"run:cancel:{run_id}"


def thread_lock_key(thread_id: UUID) -> str:
    return f"run:lock:{thread_id}"


def idempotency_key(key: str) -> str:
    return f"idem:run:{key}"


_SEQ_TTL_S = 30 * 86_400

_STREAM_MAXLEN = 10_000

_REPLAY_PAGE = 500


_NEXT_THREAD_SEQ = (
    "if redis.call('EXISTS', KEYS[1]) == 0 then "
    "  redis.call('SET', KEYS[1], ARGV[1]) "
    "end "
    "local v = redis.call('INCR', KEYS[1]) "
    "redis.call('EXPIRE', KEYS[1], ARGV[2]) "
    "return v"
)


class _Script:
    def __init__(self, redis: Any, name: str, lua: str, *, key_pattern: str) -> None:
        self._redis = redis
        self._name = name
        self._lua = lua
        self._pattern = key_pattern
        self._scripts: ScriptRegistry | None = None
        if isinstance(redis, RedisClient):
            self._scripts = ScriptRegistry(redis)
            self._scripts.register(name, lua)

    async def __call__(self, key: str, *args: str) -> Any:
        if self._scripts is not None:
            return await self._scripts.run(
                self._name, keys=(key,), args=args, key_pattern=self._pattern
            )
        return await self._redis.eval(self._lua, 1, key, *args)


class ThreadSequencer:
    def __init__(self, redis: Any) -> None:
        self._script = _Script(
            redis,
            "atlas_agent.relay.next_thread_seq",
            _NEXT_THREAD_SEQ,
            key_pattern="agent:thread:seq",
        )

    async def next(self, thread_id: UUID, *, floor: int) -> int:
        value = await self._script(thread_seq_key(thread_id), str(floor), str(_SEQ_TTL_S))
        return int(value)


@dataclass(frozen=True)
class StreamEntry:
    seq: int
    thread_seq: int
    type: str
    payload: str
    source_seq: int | None = None

    @classmethod
    def of(cls, event: TraceEvent) -> StreamEntry:
        return cls(
            event.seq,
            event.thread_seq,
            event.type.value,
            event.model_dump_json(),
            event.source_seq,
        )

    def fields(self) -> dict[str, str]:
        fields = {
            "seq": str(self.seq),
            "thread_seq": str(self.thread_seq),
            "type": self.type,
            "payload": self.payload,
        }
        if self.source_seq is not None:
            fields["source_seq"] = str(self.source_seq)
        return fields

    @staticmethod
    def position(fields: Mapping[str, str]) -> int:
        return int(fields.get("thread_seq", 0))

    @staticmethod
    def parse(fields: Mapping[str, str], thread_id: UUID, entry_id: str) -> TraceEvent | None:
        try:
            event = TraceEvent.model_validate_json(fields["payload"])
            source_seq = fields.get("source_seq")
            return event.received_at(int(source_seq)) if source_seq else event
        except Exception:
            logger.warning(
                "会话流跳过损坏事件：thread=%s entry=%s", thread_id, entry_id, exc_info=True
            )
            return None


class ThreadEventStream:
    def __init__(self, redis: Any, *, ttl_s: int) -> None:
        self._redis = redis
        self._ttl_s = ttl_s

    async def append(self, thread_id: UUID, event: TraceEvent) -> None:
        key = thread_stream_key(thread_id)
        async with self._redis.pipeline(transaction=False) as pipe:
            pipe.xadd(
                key,
                StreamEntry.of(event).fields(),
                maxlen=_STREAM_MAXLEN,
                approximate=True,
            )
            pipe.expire(key, self._ttl_s)
            await pipe.execute()

    async def tail(
        self, thread_id: UUID, *, after_seq: int, block_ms: int
    ) -> AsyncIterator[TraceEvent | None]:
        key = thread_stream_key(thread_id)
        last_id = "0-0"

        need_replay = True
        if hasattr(self._redis, "xrevrange"):
            latest = await self._redis.xrevrange(key, max="+", min="-", count=1)
            if not latest:
                need_replay = False
            else:
                tip_id, tip_fields = latest[0]
                if StreamEntry.position(tip_fields) <= after_seq:
                    last_id = tip_id
                    need_replay = False

        if need_replay:
            start = "-"
            while True:
                page = await self._redis.xrange(key, min=start, count=_REPLAY_PAGE)
                for entry_id, fields in page:
                    last_id = entry_id
                    if StreamEntry.position(fields) > after_seq:
                        event = StreamEntry.parse(fields, thread_id, entry_id)
                        if event is not None:
                            yield event
                if len(page) < _REPLAY_PAGE:
                    break
                start = f"({last_id}"

        while True:
            resp = await self._redis.xread({key: last_id}, block=block_ms, count=100)
            if not resp:
                yield None
                continue
            for _key, entries in resp:
                for entry_id, fields in entries:
                    last_id = entry_id
                    if StreamEntry.position(fields) > after_seq:
                        event = StreamEntry.parse(fields, thread_id, entry_id)
                        if event is not None:
                            yield event

    async def since(
        self, thread_id: UUID, entry_id: str | None
    ) -> tuple[str | None, list[TraceEvent]]:
        out: list[TraceEvent] = []
        # 逐页：下一页从上一页的最后一条接着读
        while True:
            start = f"({entry_id}" if entry_id else "-"
            page = await self._redis.xrange(
                thread_stream_key(thread_id), min=start, count=_REPLAY_PAGE
            )
            for entry_id, fields in page:
                event = StreamEntry.parse(fields, thread_id, entry_id)
                if event is not None:
                    out.append(event)
            if len(page) < _REPLAY_PAGE:
                return entry_id, out

    async def tip(self, thread_id: UUID) -> str:
        latest = await self._redis.xrevrange(
            thread_stream_key(thread_id), max="+", min="-", count=1
        )
        return latest[0][0] if latest else "0-0"

    async def wait_after(
        self, thread_id: UUID, entry_id: str, *, block_ms: int
    ) -> tuple[str, list[TraceEvent]]:
        out: list[TraceEvent] = []
        resp = await self._redis.xread(
            {thread_stream_key(thread_id): entry_id}, block=block_ms, count=100
        )
        for _key, entries in resp or ():
            for at, fields in entries:
                entry_id = at
                event = StreamEntry.parse(fields, thread_id, at)
                if event is not None:
                    out.append(event)
        return entry_id, out

    async def scan_run(self, thread_id: UUID, run_id: UUID, *, after_seq: int) -> list[TraceEvent]:
        out: list[TraceEvent] = []
        for entry_id, fields in await self._redis.xrange(thread_stream_key(thread_id)):
            event = StreamEntry.parse(fields, thread_id, entry_id)
            if event is None:
                continue
            if event.run_id == run_id and event.seq > after_seq:
                out.append(event)
        return out


class ThreadLock:
    _RELEASE_IF_OWNER = (
        "if redis.call('get', KEYS[1]) == ARGV[1] then return redis.call('del', KEYS[1]) end "
        "return 0"
    )

    _RENEW_IF_OWNER_OR_FREE = (
        "local v = redis.call('get', KEYS[1]) "
        "if v == false or v == ARGV[1] then "
        "  redis.call('set', KEYS[1], ARGV[1], 'PX', ARGV[2]) return 1 "
        "end "
        "return 0"
    )

    def __init__(self, redis: Any) -> None:
        self._redis = redis
        self._release = _Script(
            redis,
            "atlas_agent.relay.release_if_owner",
            self._RELEASE_IF_OWNER,
            key_pattern="agent:thread:lock",
        )

    async def acquire(self, thread_id: UUID, *, owner: UUID, ttl_s: int) -> bool:
        return bool(
            await self._redis.set(thread_lock_key(thread_id), str(owner), nx=True, ex=ttl_s)
        )

    async def release(self, thread_id: UUID, *, owner: UUID) -> None:
        await self._release(thread_lock_key(thread_id), str(owner))

    async def renew(self, owners: Mapping[UUID, UUID], *, ttl_s: float) -> None:
        if not owners:
            return
        async with self._redis.pipeline(transaction=False) as pipe:
            for thread_id, run_id in owners.items():
                pipe.eval(
                    self._RENEW_IF_OWNER_OR_FREE,
                    1,
                    thread_lock_key(thread_id),
                    str(run_id),
                    str(int(ttl_s * 1000)),
                )
            await pipe.execute()


class CancelFlags:
    TTL_S = 86_400

    def __init__(self, redis: Any) -> None:
        self._redis = redis

    async def request(self, run_id: UUID) -> None:
        await self._redis.set(cancel_key(run_id), "1", ex=self.TTL_S)

    async def renew(self, run_ids: Iterable[UUID]) -> None:
        keys = [cancel_key(run_id) for run_id in run_ids]
        if not keys:
            return
        async with self._redis.pipeline(transaction=False) as pipe:
            for key in keys:
                pipe.expire(key, self.TTL_S)
            await pipe.execute()

    async def is_set(self, run_id: UUID) -> bool:
        return bool(await self._redis.exists(cancel_key(run_id)))

    async def clear(self, run_id: UUID) -> None:
        await self._redis.delete(cancel_key(run_id))


class IdempotencyKeys:
    def __init__(self, redis: Any) -> None:
        self._redis = redis

    async def remember(self, key: str, run_id: UUID, *, ttl_s: int = 86_400) -> None:
        await self._redis.set(idempotency_key(key), str(run_id), ex=ttl_s)

    async def lookup(self, key: str) -> UUID | None:
        found = await self._redis.get(idempotency_key(key))
        return UUID(found) if found else None


class EventRelay:
    def __init__(self, redis: Any, *, ttl_s: int = 86_400) -> None:
        self._redis = redis
        self._sequencer = ThreadSequencer(redis)
        self._stream = ThreadEventStream(redis, ttl_s=ttl_s)
        self._lock = ThreadLock(redis)
        self._cancels = CancelFlags(redis)
        self._idempotency = IdempotencyKeys(redis)

    async def next_thread_seq(self, thread_id: UUID, *, floor: int) -> int:
        return await self._sequencer.next(thread_id, floor=floor)

    async def publish(self, event: TraceEvent, *, thread_id: UUID, floor: int = 0) -> TraceEvent:
        stamped = event.stamped(await self.next_thread_seq(thread_id, floor=floor))
        await self.emit(stamped, thread_id=thread_id)
        return stamped

    async def emit(self, event: TraceEvent, *, thread_id: UUID) -> None:
        await self._stream.append(thread_id, event)

    def tail_thread(
        self, thread_id: UUID, *, after_seq: int, block_ms: int
    ) -> AsyncIterator[TraceEvent | None]:
        return self._stream.tail(thread_id, after_seq=after_seq, block_ms=block_ms)

    async def events_since(
        self, thread_id: UUID, entry_id: str | None
    ) -> tuple[str | None, list[TraceEvent]]:
        return await self._stream.since(thread_id, entry_id)

    async def tip(self, thread_id: UUID) -> str:
        return await self._stream.tip(thread_id)

    async def wait_after(
        self, thread_id: UUID, entry_id: str, *, block_ms: int
    ) -> tuple[str, list[TraceEvent]]:
        return await self._stream.wait_after(thread_id, entry_id, block_ms=block_ms)

    async def run_events_after(
        self, thread_id: UUID, run_id: UUID, *, after_seq: int
    ) -> list[TraceEvent]:
        return await self._stream.scan_run(thread_id, run_id, after_seq=after_seq)

    async def request_cancel(self, run_id: UUID) -> None:
        await self._cancels.request(run_id)

    async def is_cancelled(self, run_id: UUID) -> bool:
        return await self._cancels.is_set(run_id)

    async def clear_cancel(self, run_id: UUID) -> None:
        await self._cancels.clear(run_id)

    async def renew_cancels(self, run_ids: Iterable[UUID]) -> None:
        await self._cancels.renew(run_ids)

    def subagent_admission_lock(self, tenant: UUID) -> RedisLock:
        return RedisLock(self._redis, f"run:subagent-admission:{tenant}", ttl_s=30)

    async def acquire_thread_lock(self, thread_id: UUID, *, owner: UUID, ttl_s: int) -> bool:
        return await self._lock.acquire(thread_id, owner=owner, ttl_s=ttl_s)

    async def release_thread_lock(self, thread_id: UUID, *, owner: UUID) -> None:
        await self._lock.release(thread_id, owner=owner)

    async def renew_thread_locks(self, owners: Mapping[UUID, UUID], *, ttl_s: float) -> None:
        await self._lock.renew(owners, ttl_s=ttl_s)

    async def remember_idempotency(self, key: str, run_id: UUID, *, ttl_s: int = 86_400) -> None:
        await self._idempotency.remember(key, run_id, ttl_s=ttl_s)

    async def lookup_idempotency(self, key: str) -> UUID | None:
        return await self._idempotency.lookup(key)


class RedisCancelToken:
    def __init__(self, relay: EventRelay, run_id: UUID) -> None:
        self._relay = relay
        self._run_id = run_id

    async def is_cancelled(self) -> bool:
        try:
            return await self._relay.is_cancelled(self._run_id)
        except Exception:
            logger.warning("取消信号检查失败，按未取消处理", exc_info=True)
            return False


def event_from_row(
    *,
    run_id: UUID,
    seq: int,
    ts,
    type_: str,
    depth: int,
    data: dict,
    thread_seq: int = 0,
) -> TraceEvent:
    return TraceEvent(
        seq=seq,
        thread_seq=thread_seq,
        run_id=run_id,
        ts=ts,
        type=EventType(type_),
        depth=depth,
        data=data,
    )
