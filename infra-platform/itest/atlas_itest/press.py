from __future__ import annotations

import http.client
import itertools
import json
import os
import random
import resource
import socket
import ssl
import sys
import threading
import time
from collections import Counter, deque
from concurrent.futures import ThreadPoolExecutor

FREE_MB, DISK_PERCENT = 1024, 85
SICK_S, SICK_PART, SICK_LEAST = 30, 0.05, 20
TRIES = 2

given = json.load(sys.stdin)
HOST = given["host"]
trust = ssl.create_default_context()
rows: list[tuple[str, str, float, float, str]] = []
recent: deque[tuple[float, bool]] = deque(maxlen=20_000)
says: Counter[str] = Counter()
lock = threading.Lock()
stopped: list[str] = []


class Client:
    def __init__(self) -> None:
        self.link: http.client.HTTPSConnection | None = None

    def drop(self) -> None:
        if self.link:
            self.link.close()
        self.link = None

    def ask(self, step: dict, head: dict[str, str]) -> tuple[int, bytes, list[str]]:
        body = step.get("body")
        text = None if body is None else json.dumps(body)
        sent = head | ({"Content-Type": "application/json"} if text else {})
        for left in reversed(range(TRIES)):
            fresh = self.link is None
            if self.link is None:
                self.link = http.client.HTTPSConnection(HOST, context=trust, timeout=120)
            try:
                self.link.request(step.get("method", "GET"), step["path"], text, sent)
                answer = self.link.getresponse()
                break
            except (http.client.RemoteDisconnected, ConnectionResetError, BrokenPipeError):
                self.drop()
                if fresh or not left:
                    raise
        if step.get("events") and answer.status == 200:
            data = self.follow(answer, step["events"])
            self.drop()
        else:
            data = answer.read()
        return answer.status, data, answer.headers.get_all("set-cookie") or []

    def follow(self, answer: http.client.HTTPResponse, count: int) -> bytes:
        seen, kept = 0, []
        while seen < count:
            line = answer.readline()
            if not line or line.startswith(b": ping"):
                break
            kept.append(line)
            seen += line.startswith(b"id:")
        return b"".join(kept)


def note(lane: str, name: str, began: float, outcome: str) -> None:
    now = time.time()
    with lock:
        rows.append((lane, name, began, now - began, outcome))
        recent.append((now, outcome.startswith("5")))


def said(data: bytes) -> str:
    try:
        return str(json.loads(data)["message"])[:120]
    except (ValueError, KeyError, TypeError):
        return data[:80].decode(errors="replace")


def one(lane: dict, client: Client, step: dict, head: dict[str, str]) -> bool:
    began = time.time()
    try:
        status, data, cookies = client.ask(step, head)
        outcome = "ok" if status < 400 else str(status)
        if status >= 400:
            with lock:
                says[f"{status} {said(data)}"] += 1
        if outcome == "ok" and step.get("expect") and step["expect"].encode() not in data:
            outcome = "内容不对"
    except Exception as error:
        client.drop()
        outcome, cookies = type(error).__name__, []
    note(lane["name"], step["name"], began, outcome)
    if step.get("signs") and outcome == "ok":
        head["Cookie"] = "; ".join(c.split(";", 1)[0] for c in cookies)
    return outcome == "ok"


def play(lane: dict, clients: list[Client], turn: list[dict], head: dict[str, str]) -> None:
    first = [s for s in turn if s.get("signs")]
    rest = [s for s in turn if not s.get("signs")]
    for step in first:
        one(lane, clients[0], step, head)
    began = time.time()
    if len(clients) > 1:
        free = deque(clients)

        def lent(step: dict) -> bool:
            client = free.pop()
            try:
                return one(lane, client, step, head)
            finally:
                free.append(client)

        with ThreadPoolExecutor(len(clients)) as pool:
            passed = all(list(pool.map(lent, rest)))
    else:
        passed = all([one(lane, clients[0], step, head) for step in rest])
    if lane.get("whole"):
        note(lane["name"], lane["whole"], began, "ok" if passed else "有没成的")


def work(lane: dict, number: int, turns: itertools.count, begins: float) -> None:
    clients = [Client() for _ in range(lane.get("parallel", 1))]
    rounds, person = lane["rounds"], lane["people"][number % len(lane["people"])]
    time.sleep(max(0.0, begins + lane.get("arrive_s", 0) * number / lane["workers"] - time.time()))
    first, count = time.time(), lane.get("count", 0)
    ends = begins + lane.get("seconds", 0)
    while not stopped:
        with lock:
            at = next(turns)
        if count and at >= count:
            break
        play(lane, clients, rounds[at % len(rounds)], {"Origin": f"https://{HOST}"} | person)
        if not count and time.time() >= ends:
            break
        if lane.get("every_s"):
            time.sleep(lane["every_s"] - (time.time() - first) % lane["every_s"])
        elif lane.get("pause"):
            time.sleep(random.uniform(*lane["pause"]))
    for client in clients:
        client.drop()


def guard(done: threading.Event) -> None:
    while not done.wait(5):
        now = time.time()
        with lock:
            half = [bad for at, bad in recent if now - SICK_S < at <= now - SICK_S / 2]
            rest = [bad for at, bad in recent if at > now - SICK_S / 2]
        if not given.get("stubborn") and all(
            len(p) >= SICK_LEAST and sum(p) > SICK_PART * len(p) for p in (half, rest)
        ):
            stopped.append("5xx 超过 5% 持续了 30 秒")
        with open("/proc/meminfo") as file:
            free = next(int(x.split()[1]) // 1024 for x in file if x.startswith("MemAvailable"))
        disk = os.statvfs("/")
        used = 100 * (1 - disk.f_bavail / (disk.f_blocks - disk.f_bfree + disk.f_bavail))
        if free < FREE_MB or used >= DISK_PERCENT:
            stopped.append(f"可用内存 {free} MB，磁盘 {used:.0f}%")
        if stopped:
            return


resource.setrlimit(resource.RLIMIT_NOFILE, (8192, 8192))
socket.setdefaulttimeout(120)
done = threading.Event()
threading.Thread(target=guard, args=(done,), daemon=True).start()
began = time.time()
threads = []
for lane in given["lanes"]:
    turns = itertools.count()
    begins = began + 1 + lane.get("after_s", 0)
    for n in range(lane["workers"]):
        threads.append(threading.Thread(target=work, args=(lane, n, turns, begins)))
for thread in threads:
    thread.start()
for thread in threads:
    thread.join()
done.set()
spent = time.process_time() / (time.time() - began)
found = {"rows": rows, "stopped": stopped[:1], "cpu": round(spent, 2), "says": says}
print(json.dumps(found, ensure_ascii=False))
