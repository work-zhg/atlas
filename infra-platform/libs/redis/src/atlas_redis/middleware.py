from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, field
from typing import Any, Literal, Protocol

from redis.exceptions import ConnectionError as RedisConnectionError
from redis.exceptions import TimeoutError as RedisTimeoutError

from .errors import CircuitOpen, CommandForbidden, PayloadTooLarge, RedisUnavailable

__all__ = [
    "FAIL_OPEN_FALLBACK",
    "CircuitBreaker",
    "CommandContext",
    "GuardMiddleware",
    "NextCall",
    "RedisMiddleware",
    "ResilienceMiddleware",
    "TelemetryMiddleware",
    "TelemetrySnapshot",
]

logger = logging.getLogger(__name__)

FAIL_OPEN_FALLBACK: Any = object()

DEFAULT_FORBIDDEN_COMMANDS: frozenset[str] = frozenset(
    {
        "KEYS",
        "FLUSHDB",
        "FLUSHALL",
        "MONITOR",
        "DEBUG",
        "SHUTDOWN",
        "SLAVEOF",
        "REPLICAOF",
        "CONFIG",
    }
)

IDEMPOTENT_READ_COMMANDS: frozenset[str] = frozenset(
    {
        "GET",
        "MGET",
        "EXISTS",
        "TTL",
        "PTTL",
        "HGET",
        "HGETALL",
        "HMGET",
        "SISMEMBER",
        "SMEMBERS",
        "SCARD",
        "ZSCORE",
        "ZCARD",
        "XRANGE",
        "XREVRANGE",
        "XLEN",
        "PING",
    }
)

BLOCKING_COMMANDS: frozenset[str] = frozenset(
    {"XREAD", "XREADGROUP", "BLPOP", "BRPOP", "BLMOVE", "BLMPOP", "BZPOPMIN", "BZPOPMAX", "WAIT"}
)

_TRANSPORT_ERRORS = (RedisConnectionError, RedisTimeoutError, TimeoutError, OSError)


def _arg_bytes(value: Any) -> int:
    if isinstance(value, bytes | bytearray | memoryview):
        return len(value)
    if isinstance(value, str):
        return len(value.encode("utf-8"))
    return 0


def estimate_payload_bytes(command: str, args: Sequence[Any]) -> int:
    if command in IDEMPOTENT_READ_COMMANDS:
        return 0
    return sum(_arg_bytes(a) for a in args)


@dataclass(slots=True)
class CommandContext:
    service: str
    command: str
    args: tuple[Any, ...] = ()
    keys: tuple[str, ...] = ()
    key_pattern: str = ""
    fail_open: bool = False
    is_pipeline: bool = False
    subcommands: tuple[str, ...] = ()
    payload_bytes: int = 0
    meta: dict[str, Any] = field(default_factory=dict)


NextCall = Callable[[CommandContext], Awaitable[Any]]


class RedisMiddleware(Protocol):
    async def __call__(self, ctx: CommandContext, call_next: NextCall) -> Any: ...


class GuardMiddleware:
    def __init__(
        self,
        *,
        forbid_dangerous: bool = True,
        forbidden_commands: frozenset[str] = DEFAULT_FORBIDDEN_COMMANDS,
        warn_bytes: int = 256 * 1024,
        max_bytes: int | None = 4 * 1024 * 1024,
    ) -> None:
        self._forbid = forbid_dangerous
        self._forbidden = forbidden_commands
        self._warn_bytes = warn_bytes
        self._max_bytes = max_bytes

    async def __call__(self, ctx: CommandContext, call_next: NextCall) -> Any:
        if self._forbid:
            names = ctx.subcommands if ctx.is_pipeline else (ctx.command,)
            for name in names:
                upper = name.upper()
                if upper in self._forbidden:
                    raise CommandForbidden(upper)

        size = ctx.payload_bytes or estimate_payload_bytes(ctx.command, ctx.args)
        if self._max_bytes is not None and size > self._max_bytes:
            raise PayloadTooLarge(ctx.command, size, self._max_bytes)
        if self._warn_bytes > 0 and size > self._warn_bytes:
            logger.warning(
                "Redis 写入载荷偏大：service=%s cmd=%s pattern=%s bytes=%d",
                ctx.service,
                ctx.command,
                ctx.key_pattern or "<unspecified>",
                size,
            )
        return await call_next(ctx)


@dataclass
class TelemetrySnapshot:
    total_commands: int = 0
    errors: int = 0
    slow_commands: int = 0
    degraded: int = 0


def _try_get_tracer() -> Any | None:
    try:
        from opentelemetry import trace

        return trace.get_tracer("atlas_redis")
    except Exception:
        return None


class TelemetryMiddleware:
    def __init__(self, *, slow_ms: float = 50.0, enable_otel: bool = True) -> None:
        self._slow_ms = slow_ms
        self._tracer = _try_get_tracer() if enable_otel else None
        self.stats = TelemetrySnapshot()

    async def __call__(self, ctx: CommandContext, call_next: NextCall) -> Any:
        self.stats.total_commands += 1
        started = time.monotonic()
        span_cm = (
            self._tracer.start_as_current_span(f"redis.{ctx.command.lower()}")
            if self._tracer is not None
            else None
        )
        if span_cm is None:
            return await self._run(ctx, call_next, started, None)
        with span_cm as span:
            span.set_attribute("db.system", "redis")
            span.set_attribute("db.operation", ctx.command)
            span.set_attribute("atlas.redis.service", ctx.service)
            if ctx.key_pattern:
                span.set_attribute("atlas.redis.key_pattern", ctx.key_pattern)
            return await self._run(ctx, call_next, started, span)

    async def _run(
        self, ctx: CommandContext, call_next: NextCall, started: float, span: Any | None
    ) -> Any:
        try:
            result = await call_next(ctx)
        except Exception as exc:
            self.stats.errors += 1
            if span is not None:
                span.record_exception(exc)
            raise
        else:
            if result is FAIL_OPEN_FALLBACK:
                self.stats.degraded += 1
            return result
        finally:
            elapsed_ms = (time.monotonic() - started) * 1000.0
            if span is not None:
                span.set_attribute("atlas.redis.duration_ms", round(elapsed_ms, 2))
            waits = ctx.command.upper() in BLOCKING_COMMANDS
            if elapsed_ms >= self._slow_ms and not waits:
                self.stats.slow_commands += 1
                logger.warning(
                    "Redis 慢命令：service=%s cmd=%s pattern=%s duration_ms=%.1f",
                    ctx.service,
                    ctx.command,
                    ctx.key_pattern or "<unspecified>",
                    elapsed_ms,
                )


class CircuitBreaker:
    def __init__(
        self,
        *,
        service: str,
        failure_threshold: int = 5,
        recovery_s: float = 10.0,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._service = service
        self._threshold = failure_threshold
        self._recovery_s = recovery_s
        self._clock = clock
        self._state: Literal["closed", "open", "half_open"] = "closed"
        self._failures = 0
        self._opened_at = 0.0
        self._probe_in_flight = False

    @property
    def state(self) -> Literal["closed", "open", "half_open"]:
        if self._state == "open" and (self._clock() - self._opened_at) >= self._recovery_s:
            return "half_open"
        return self._state

    def before_call(self) -> None:
        now = self._clock()
        if self._state == "open":
            elapsed = now - self._opened_at
            if elapsed < self._recovery_s:
                raise CircuitOpen(self._service, self._recovery_s - elapsed)
            self._state = "half_open"
            self._probe_in_flight = False
        if self._state == "half_open":
            if self._probe_in_flight:
                raise CircuitOpen(self._service, 0.5)
            self._probe_in_flight = True

    def on_success(self) -> None:
        self._failures = 0
        self._state = "closed"
        self._probe_in_flight = False

    def on_failure(self) -> None:
        self._probe_in_flight = False
        if self._state == "half_open":
            self._state = "open"
            self._opened_at = self._clock()
            return
        self._failures += 1
        if self._failures >= self._threshold:
            self._state = "open"
            self._opened_at = self._clock()
            logger.error(
                "Redis 熔断器开启：service=%s consecutive_failures=%d recovery_s=%.1f",
                self._service,
                self._failures,
                self._recovery_s,
            )


class ResilienceMiddleware:
    def __init__(
        self,
        breaker: CircuitBreaker,
        *,
        retry_backoff_s: float = 0.02,
        idempotent_reads: frozenset[str] = IDEMPOTENT_READ_COMMANDS,
    ) -> None:
        self.breaker = breaker
        self._retry_backoff_s = retry_backoff_s
        self._idempotent_reads = idempotent_reads

    async def __call__(self, ctx: CommandContext, call_next: NextCall) -> Any:
        try:
            self.breaker.before_call()
        except CircuitOpen as exc:
            if ctx.fail_open:
                logger.warning(
                    "Redis 熔断中，软状态降级：service=%s cmd=%s", ctx.service, ctx.command
                )
                return FAIL_OPEN_FALLBACK
            raise exc

        can_retry = (not ctx.is_pipeline) and (ctx.command.upper() in self._idempotent_reads)
        attempts = 2 if can_retry else 1
        last_exc: Exception | None = None

        for attempt in range(attempts):
            try:
                result = await call_next(ctx)
            except _TRANSPORT_ERRORS as exc:
                last_exc = exc
                if attempt + 1 < attempts:
                    if self._retry_backoff_s > 0:
                        await asyncio.sleep(self._retry_backoff_s)
                    continue
                self.breaker.on_failure()
                if ctx.fail_open:
                    logger.warning(
                        "Redis 传输异常，软状态降级：service=%s cmd=%s err=%s",
                        ctx.service,
                        ctx.command,
                        exc,
                    )
                    return FAIL_OPEN_FALLBACK
                raise RedisUnavailable(f"Redis {ctx.command} 失败：{exc}") from exc
            else:
                self.breaker.on_success()
                return result

        assert last_exc is not None
        raise RedisUnavailable(f"Redis {ctx.command} 失败：{last_exc}") from last_exc
