from __future__ import annotations

import asyncio
from collections.abc import Callable
from typing import Protocol

__all__ = ["Clock", "SystemClock", "Timer", "TimerHandle"]


class TimerHandle(Protocol):
    def cancel(self) -> None: ...


class Clock(Protocol):
    def now(self) -> float: ...

    def call_later(self, delay: float, callback: Callable[[], None]) -> TimerHandle: ...


class SystemClock:
    def now(self) -> float:
        return asyncio.get_running_loop().time()

    def call_later(self, delay: float, callback: Callable[[], None]) -> TimerHandle:
        return asyncio.get_running_loop().call_later(max(delay, 0.0), callback)


class Timer:
    def __init__(self, clock: Clock, callback: Callable[[], None], *, name: str = "") -> None:
        self._clock = clock
        self._callback = callback
        self.name = name
        self._duration: float | None = None
        self._deadline: float | None = None
        self._remaining: float | None = None
        self._handle: TimerHandle | None = None

    @property
    def running(self) -> bool:
        return self._deadline is not None

    @property
    def paused(self) -> bool:
        return self._remaining is not None

    @property
    def remaining(self) -> float | None:
        if self._deadline is not None:
            return max(self._deadline - self._clock.now(), 0.0)
        return self._remaining

    def start(self, duration: float) -> None:
        self._duration = duration
        self._arm(duration)

    def reset(self, duration: float | None = None) -> None:
        if duration is not None:
            self._duration = duration
        if self._duration is None:
            raise RuntimeError(f"计时器 {self.name!r} 从未 start 过，无法 reset")
        self._arm(self._duration)

    def pause(self) -> None:
        if self._deadline is None:
            return
        self._remaining = max(self._deadline - self._clock.now(), 0.0)
        self._disarm()

    def resume(self) -> None:
        if self._remaining is None:
            return
        remaining = self._remaining
        self._arm(remaining)

    def stop(self) -> None:
        self._disarm()
        self._remaining = None

    def _arm(self, delay: float) -> None:
        self._disarm()
        self._remaining = None
        self._deadline = self._clock.now() + delay
        self._handle = self._clock.call_later(delay, self._fire)

    def _disarm(self) -> None:
        if self._handle is not None:
            self._handle.cancel()
            self._handle = None
        self._deadline = None

    def _fire(self) -> None:
        self._handle = None
        self._deadline = None
        self._callback()
