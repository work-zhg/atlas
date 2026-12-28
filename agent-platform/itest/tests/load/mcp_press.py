from __future__ import annotations

import http.client
import json
import math
import resource
import sys
import threading
import time
from collections import Counter
from urllib.parse import urlsplit

lanes = json.load(sys.stdin)
took: dict[str, list[float]] = {lane["name"]: [] for lane in lanes}
wrong: dict[str, Counter[str]] = {lane["name"]: Counter() for lane in lanes}
lock = threading.Lock()


class Client:
    def __init__(self, lane: dict) -> None:
        self.where = urlsplit(lane["url"])
        self.head = {
            "content-type": "application/json",
            "accept": "application/json, text/event-stream",
            "authorization": f"Bearer {lane['key']}",
        }
        self.count = 0
        self.connect()

    def connect(self) -> None:
        secure = self.where.scheme == "https"
        kind = http.client.HTTPSConnection if secure else http.client.HTTPConnection
        self.link = kind(self.where.hostname or "", self.where.port, timeout=60)

    def send(self, method: str, params: dict | None, note: bool = False) -> tuple[int, str]:
        self.count += 1
        body: dict = {"jsonrpc": "2.0", "method": method}
        body |= {} if params is None else {"params": params}
        body |= {} if note else {"id": self.count}
        self.link.request("POST", self.where.path, json.dumps(body), self.head)
        answer = self.link.getresponse()
        if found := answer.headers.get("mcp-session-id"):
            self.head["mcp-session-id"] = found
        return answer.status, answer.read().decode()

    def begin(self) -> None:
        about = {"name": "itest", "version": "1"}
        first = {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": about}
        status, text = self.send("initialize", first)
        assert status == 200, text[:300]
        self.head["mcp-protocol-version"] = "2025-06-18"
        self.send("notifications/initialized", None, note=True)


def work(lane: dict, number: int, ends: float) -> None:
    client, name = Client(lane), lane["name"]
    client.begin()
    turn = 0
    while time.monotonic() < ends:
        turn += 1
        who = f"客户{number}-{turn}"
        began, fault = time.monotonic(), ""
        try:
            asked = {"name": "query", "arguments": {"name": who}}
            status, text = client.send("tools/call", asked)
            if status != 200:
                fault = f"{status}"
            elif who not in text and who.encode("unicode_escape").decode() not in text:
                fault = "结果和参数对不上"
        except (OSError, http.client.HTTPException) as error:
            fault = type(error).__name__
            client.connect()
        with lock:
            took[name].append(time.monotonic() - began)
            if fault:
                wrong[name][fault] += 1


start = time.monotonic()
threads = [
    threading.Thread(target=work, args=(lane, n, start + lane["seconds"]))
    for lane in lanes
    for n in range(lane["workers"])
]
for one in threads:
    one.start()
for one in threads:
    one.join()
used = resource.getrusage(resource.RUSAGE_SELF)


def at(rows: list[float], percent: float) -> float:
    ordered = sorted(rows)
    return round(ordered[max(0, math.ceil(len(ordered) * percent / 100) - 1)] * 1000, 1)


done = {
    lane["name"]: {
        "并发": lane["workers"],
        "次数": len(took[lane["name"]]),
        "每秒": round(len(took[lane["name"]]) / lane["seconds"], 1),
        "中间值 ms": at(took[lane["name"]], 50),
        "95% ms": at(took[lane["name"]], 95),
        "最慢 ms": at(took[lane["name"]], 100),
        "没成": dict(wrong[lane["name"]]),
    }
    for lane in lanes
}
busy = round((used.ru_utime + used.ru_stime) / (time.monotonic() - start), 2)
print(json.dumps({"结果": done, "加压程序占处理器": busy}))
