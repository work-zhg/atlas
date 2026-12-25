from __future__ import annotations

__all__ = [
    "CircuitOpen",
    "CommandForbidden",
    "PayloadTooLarge",
    "RedisMiddlewareError",
    "RedisUnavailable",
]


class RedisMiddlewareError(Exception):
    pass


class CommandForbidden(RedisMiddlewareError):
    def __init__(self, command: str) -> None:
        super().__init__(f"禁止执行危险 Redis 命令：{command}")
        self.command = command


class PayloadTooLarge(RedisMiddlewareError):
    def __init__(self, command: str, size_bytes: int, max_bytes: int) -> None:
        super().__init__(
            f"Redis 写入载荷超限：{command} 为 {size_bytes} 字节，超过上限 {max_bytes} 字节"
        )
        self.command = command
        self.size_bytes = size_bytes
        self.max_bytes = max_bytes


class RedisUnavailable(RedisMiddlewareError):
    pass


class CircuitOpen(RedisUnavailable):
    def __init__(self, service: str, retry_after_s: float) -> None:
        super().__init__(f"Redis 熔断器开启（service={service}），约 {retry_after_s:.1f}s 后重试")
        self.service = service
        self.retry_after_s = retry_after_s
