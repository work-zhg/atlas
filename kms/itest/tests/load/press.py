from __future__ import annotations

import base64
import http.client
import json
import math
import os
import resource
import sys
import threading
import time
from collections import Counter
from urllib.parse import urlsplit

given = json.load(sys.stdin)
where = urlsplit(given["url"])
head = {"content-type": "application/json", "X-Caller-App": given["app"]}
size, workers = given["batch"], given["workers"]
sealed: list[str] = []
took: list[float] = []
wrong: Counter[str] = Counter()
lock = threading.Lock()


def send(link: http.client.HTTPConnection, path: str, body: object) -> tuple[int, dict]:
    link.request("POST", f"{where.path}/{path}", json.dumps(body), head)
    answer = link.getresponse()
    return answer.status, json.loads(answer.read() or b"{}")


def opened() -> http.client.HTTPConnection:
    return http.client.HTTPConnection(where.hostname or "", where.port, timeout=30)


def prepare(count: int = 1000) -> None:
    link = opened()
    for start in range(0, count, 100):
        texts = [base64.b64encode(os.urandom(200)).decode() for _ in range(start, start + 100)]
        status, body = send(link, "encrypt/batch", {"key": given["key"], "plaintexts": texts})
        assert status == 200, body
        sealed.extend(item["ciphertext"] for item in body["items"])


def press(number: int, ends: float) -> None:
    link, turn = opened(), number * 37
    while time.monotonic() < ends:
        turn += 1
        chosen = [sealed[(turn * size + n) % len(sealed)] for n in range(size)]
        single = size == 1
        body = {"ciphertext": chosen[0]} if single else {"ciphertexts": chosen}
        began, fault = time.monotonic(), ""
        try:
            status, back = send(link, "decrypt" if single else "decrypt/batch", body)
            fault = "" if status == 200 else f"{status} {back.get('code')}"
            if not single and any("error" in item for item in back.get("items", [])):
                fault = "有的条目没解开"
        except OSError as error:
            fault, link = type(error).__name__, opened()
        with lock:
            took.append(time.monotonic() - began)
            if fault:
                wrong[fault] += 1


prepare()
start = time.monotonic()
threads = [
    threading.Thread(target=press, args=(n, start + given["seconds"])) for n in range(workers)
]
for one in threads:
    one.start()
for one in threads:
    one.join()
lasted, took = time.monotonic() - start, sorted(took)
used = resource.getrusage(resource.RUSAGE_SELF)


def at(percent: float) -> float:
    return round(took[max(0, math.ceil(len(took) * percent / 100) - 1)] * 1000, 1)


print(
    json.dumps(
        {
            "并发": workers,
            "每次几条": size,
            "请求数": len(took),
            "每秒请求": round(len(took) / lasted, 1),
            "每秒条数": round(len(took) * size / lasted, 1),
            "中间值 ms": at(50),
            "95% ms": at(95),
            "最慢 ms": at(100),
            "没成": dict(wrong),
            "加密条数": len(sealed),
            "解密条数": len(took) * size,
            "加压程序占处理器": round((used.ru_utime + used.ru_stime) / lasted, 2),
        }
    )
)
