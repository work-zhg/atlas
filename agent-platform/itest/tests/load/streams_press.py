from __future__ import annotations

import asyncio
import json
import resource
import ssl
import sys
import time
from collections import Counter

given = json.load(sys.stdin)
host, paths = given["host"], given["paths"]
FIRST, ALL, HOLD_S = given["first"], given["all"], given["hold_s"]
PING_S = 45


class Watcher:
    def __init__(self, path: str) -> None:
        self.path, self.code, self.lost = path, "", ""
        self.busy = ""
        self.took = 0.0
        self.pings = 0
        self.task: asyncio.Task | None = None

    async def open(self) -> None:
        began = time.monotonic()
        try:
            self.reader, self.writer = await asyncio.open_connection(
                "127.0.0.1", 443, ssl=ssl.create_default_context(), server_hostname=host
            )
            head = (
                f"GET {self.path} HTTP/1.1\r\nHost: {host}\r\nCookie: {given['cookie']}\r\n"
                "Accept: text/event-stream\r\n\r\n"
            )
            self.writer.write(head.encode())
            await self.writer.drain()
            answer = await asyncio.wait_for(self.reader.readuntil(b"\r\n\r\n"), 60)
            self.code = answer.split(b" ", 2)[1].decode()
            if self.code != "200":
                self.busy = (await asyncio.wait_for(self.reader.read(2000), 10)).decode()
        except Exception as error:
            self.code = type(error).__name__
        self.took = time.monotonic() - began
        if self.code == "200":
            self.task = asyncio.create_task(self.stay())

    async def stay(self) -> None:
        try:
            while True:
                text = await asyncio.wait_for(self.reader.read(4096), PING_S)
                if not text:
                    self.lost = "对方关了"
                    return
                self.pings += text.count(b": ping")
        except TimeoutError:
            self.lost = f"{PING_S} 秒没有心跳"
        except asyncio.CancelledError:
            raise
        except Exception as error:
            self.lost = type(error).__name__

    async def close(self) -> None:
        if self.task:
            self.task.cancel()
        if hasattr(self, "writer"):
            self.writer.close()


async def opened(watchers: list[Watcher]) -> dict:
    began = time.monotonic()
    await asyncio.gather(*(w.open() for w in watchers))
    refused = [w for w in watchers if w.code != "200"]
    return {
        "结果": Counter(w.code for w in watchers),
        "全部连上用了": round(time.monotonic() - began, 1),
        "最慢一个": round(max(w.took for w in watchers), 1),
        "被拒绝的说法": sorted({w.busy[-300:] for w in refused})[:2],
    }


def lost(watchers: list[Watcher]) -> Counter:
    return Counter(w.lost for w in watchers if w.lost)


async def main() -> None:
    found = {}

    def tell(what: str, more: object) -> None:
        found[what] = more
        print(json.dumps({"at": time.time(), what: more}, ensure_ascii=False), flush=True)

    first = [Watcher(p) for p in paths[:FIRST]]
    tell("开第一批", await opened(first))
    await asyncio.sleep(HOLD_S)
    tell("保持以后", {"断开的": lost(first), "心跳最少": min(w.pings for w in first)})
    rest = [Watcher(p) for p in paths[FIRST:ALL]]
    tell("开到上限以上", await opened(rest))
    await asyncio.sleep(40)
    tell("第一批受影响的", lost(first))
    await asyncio.gather(*(w.close() for w in first + rest))
    again = [Watcher(p) for p in paths[:FIRST]]
    tell("断开后马上重连", await opened(again))
    await asyncio.sleep(20)
    tell("重连以后断开的", lost(again))
    await asyncio.gather(*(w.close() for w in again))


resource.setrlimit(resource.RLIMIT_NOFILE, (4096, 4096))
asyncio.run(main())
