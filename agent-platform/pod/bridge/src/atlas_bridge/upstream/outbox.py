from __future__ import annotations

import asyncio
import logging
from collections import deque
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import Protocol

from atlas_host import Model
from atlas_jsonrpc import ChannelClosed, Notification, Request, encode

from .ports import MessageKind

__all__ = ["Entry", "Outbox", "OutboxCapacity", "UpstreamSink"]

logger = logging.getLogger(__name__)

DEFAULT_MAX_BYTES = 64 * 1024 * 1024


class UpstreamSink(Protocol):
    async def send_text(self, text: str) -> None: ...


@dataclass(slots=True, eq=False)
class Entry:
    seq: int | None
    kind: MessageKind
    text: str
    conn: UpstreamSink | None = None
    evicted: bool = False
    request_id: int | None = None

    @property
    def size(self) -> int:
        return len(self.text)


class OutboxCapacity:
    def __init__(self, max_bytes: int, now: Callable[[], float]) -> None:
        self.max_bytes = max_bytes
        self._now = now
        self._full_since: float | None = None

    def exceeded(self, held: int) -> bool:
        return held > self.max_bytes

    def admit(self, held: int) -> bool:
        if not self.exceeded(held):
            self._full_since = None
            return True
        if self._full_since is None:
            self._full_since = self._now()
        return False

    def victims(self, retained: Iterable[Entry], held: int) -> list[Entry]:
        out: list[Entry] = []
        for entry in retained:
            if not self.exceeded(held):
                break
            if entry.kind == "data":
                out.append(entry)
                held -= entry.size
        if self.exceeded(held):
            logger.error("补发缓冲被控制消息占满（%d 字节），无法再淘汰", held)
        return out

    def full_for(self) -> float:
        return 0.0 if self._full_since is None else self._now() - self._full_since


class Outbox:
    def __init__(
        self,
        *,
        max_bytes: int = DEFAULT_MAX_BYTES,
        clock: Callable[[], float] | None = None,
    ) -> None:
        self.capacity = OutboxCapacity(
            max_bytes, clock or (lambda: asyncio.get_running_loop().time())
        )
        self._seq = 0
        self._queue: deque[Entry] = deque()
        self._retained: deque[Entry] = deque()
        self._bytes = 0
        self._conn: UpstreamSink | None = None
        self._released = False
        self._wake = asyncio.Event()
        self._idle = asyncio.Event()
        self._idle.set()
        self._writable = asyncio.Event()
        self._writable.set()
        self.acked = 0
        self._awaiting: dict[int, Entry] = {}
        self.gaps: list[tuple[int, int]] = []

    @property
    def last_seq(self) -> int:
        return self._seq

    def put_notification(
        self, method: str, build: Callable[[int], Model], *, kind: MessageKind
    ) -> int:
        seq = self._seq + 1
        text = encode(Notification(method, build(seq).to_wire()))
        self._seq = seq
        self._retain(Entry(seq, kind, text))
        return seq

    def put_request(self, method: str, build: Callable[[int], Model], *, request_id: int) -> int:
        seq = self._seq + 1
        text = encode(Request(request_id, method, build(seq).to_wire()))
        self._seq = seq
        self._retain(Entry(seq, "control", text, request_id=request_id))
        return seq

    def answered(self, request_id: int) -> None:
        entry = self._awaiting.pop(request_id, None)
        if entry is not None:
            self._bytes -= entry.size
            self._check_capacity()
            return
        for entry in self._retained:
            if entry.request_id == request_id:
                entry.request_id = None
                return

    def put_response(self, conn: UpstreamSink, text: str) -> None:
        self._enqueue(Entry(None, "control", text, conn))

    def _retain(self, entry: Entry) -> None:
        self._retained.append(entry)
        self._bytes += entry.size
        self._enqueue(entry)
        self._check_capacity()

    def _enqueue(self, entry: Entry) -> None:
        self._queue.append(entry)
        self._idle.clear()
        self._wake.set()

    @property
    def bytes_held(self) -> int:
        return self._bytes

    async def wait_writable(self) -> None:
        while self._conn is not None and self.capacity.exceeded(self._bytes):
            self._writable.clear()
            await self._writable.wait()

    def _check_capacity(self) -> None:
        if self._conn is None and self.capacity.exceeded(self._bytes):
            for entry in self.capacity.victims(self._retained, self._bytes):
                self._retained.remove(entry)
                self._bytes -= entry.size
                entry.evicted = True
                self._add_gap(entry.seq)  # type: ignore[arg-type]
        if self.capacity.admit(self._bytes):
            self._writable.set()
        else:
            self._writable.clear()

    def _add_gap(self, seq: int) -> None:
        if self.gaps and self.gaps[-1][1] == seq - 1:
            self.gaps[-1] = (self.gaps[-1][0], seq)
        else:
            self.gaps.append((seq, seq))
        self.gaps.sort()

    def ack(self, seq: int) -> None:
        if seq <= self.acked:
            return
        self.acked = min(seq, self._seq)
        while self._retained and self._retained[0].seq <= self.acked:  # type: ignore[operator]
            entry = self._retained.popleft()
            if entry.request_id is not None:
                self._awaiting[entry.request_id] = entry
            else:
                self._bytes -= entry.size
        self.gaps = [(a, b) for a, b in self.gaps if b > self.acked]
        self._check_capacity()

    @property
    def retained(self) -> int:
        return len(self._retained)

    def bind(self, conn: UpstreamSink | None) -> None:
        self._conn = conn
        self._released = False
        self._check_capacity()
        if conn is None:
            self._writable.set()
        self._wake.set()

    def release(self, conn: UpstreamSink) -> None:
        if conn is self._conn and not self._released:
            self._released = True
            self._wake.set()

    def resend_plan(self, last_seq: int) -> tuple[int, list[tuple[int, int]]]:
        self.ack(last_seq)
        first = next((e.seq for e in self._retained), None)
        resend_from = first if first is not None else self._seq + 1
        gaps = [(max(a, last_seq + 1), b) for a, b in self.gaps if b > last_seq]
        return resend_from, gaps

    def rewind(self, conn: UpstreamSink, response_text: str) -> None:
        own_responses = [e for e in self._queue if e.seq is None and e.conn is conn]
        awaiting = sorted(self._awaiting.values(), key=lambda e: e.seq or 0)
        self._queue = deque(
            [
                Entry(None, "control", response_text, conn),
                *awaiting,
                *self._retained,
                *own_responses,
            ]
        )
        if conn is self._conn:
            self._released = True
        self._idle.clear()
        self._wake.set()

    @property
    def conn(self) -> UpstreamSink | None:
        return self._conn

    async def drained(self) -> None:
        await self._idle.wait()

    async def pump(self) -> None:
        while True:
            await self._wake.wait()
            self._wake.clear()
            while self._queue and self._conn is not None and self._released:
                entry, conn = self._queue[0], self._conn
                if entry.evicted or (entry.conn is not None and entry.conn is not conn):
                    self._queue.popleft()
                    continue
                try:
                    await conn.send_text(entry.text)
                except ChannelClosed:
                    if self._conn is conn:
                        self._conn = None
                    break
                if self._queue and self._queue[0] is entry:
                    self._queue.popleft()
            if not self._queue or self._conn is None or not self._released:
                self._idle.set()

    def pending(self) -> list[Entry]:
        return list(self._queue)
