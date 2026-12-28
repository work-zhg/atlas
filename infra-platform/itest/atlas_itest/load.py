from __future__ import annotations

import json
import math
import subprocess
import threading
import time
from collections import Counter, defaultdict
from collections.abc import Callable, Iterator, Sequence
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .api import Api
from .cluster import Cluster
from .company import Company, Person, new_password, role_id, root_dept, sign_in
from .config import Config

PRESS = Path(__file__).with_name("press.py")
FREE_MB, DISK_PERCENT = 1024, 85
SICK_S, SICK_PART, SICK_LEAST = 30, 0.05, 20
OK = "ok"
WATCH = r"""
export KUBECONFIG=/etc/kubernetes/admin.conf
while :; do
  free -m | awk '/^Mem/{print "memory", $7}'
  df --output=pcent / | awk 'NR==2{print "disk", $1+0}'
  awk '{print "load", $1}' /proc/loadavg
  kubectl top pod -A --no-headers 2>/dev/null | awk '{print "pod", $2, $3+0, $4+0}'
  kubectl get pod -A --no-headers |
    awk '$1 !~ /^atlas-(sbx|cli|itest|etl)$/ && $4 == "Running" {print "state", $2, $3, $5}'
  echo end || exit
  sleep 5
done
"""


@dataclass
class Stats:
    _rows: dict[str, list[tuple[float, str]]] = field(default_factory=lambda: defaultdict(list))
    _recent: list[tuple[float, bool]] = field(default_factory=list)
    _lock: threading.Lock = field(default_factory=threading.Lock)

    def add(self, name: str, seconds: float, outcome: str = OK) -> None:
        with self._lock:
            self._rows[name].append((seconds, outcome))
            self._recent.append((time.monotonic(), outcome.startswith("5")))

    @contextmanager
    def timed(self, name: str) -> Iterator[None]:
        began, outcome = time.monotonic(), OK
        try:
            yield
        except Exception as error:
            outcome = str(getattr(error, "status", "") or type(error).__name__)
            raise
        finally:
            self.add(name, time.monotonic() - began, outcome)

    def attempt(self, name: str, call: Callable[[], Any]) -> Any:
        try:
            with self.timed(name):
                return call()
        except Exception:
            return None

    @property
    def sick(self) -> bool:
        now = time.monotonic()
        with self._lock:
            half = [bad for at, bad in self._recent if now - SICK_S < at <= now - SICK_S / 2]
            rest = [bad for at, bad in self._recent if at > now - SICK_S / 2]
        return all(
            len(part) >= SICK_LEAST and sum(part) > SICK_PART * len(part) for part in (half, rest)
        )

    def count(self, name: str) -> int:
        return len(self._rows[name])

    def failed(self, *names: str) -> dict[str, int]:
        rows = [r for n in names or tuple(self._rows) for r in self._rows[n]]
        return dict(Counter(outcome for _, outcome in rows if outcome != OK))

    def at(self, name: str, percent: float = 95) -> float:
        rows = sorted(seconds for seconds, outcome in self._rows[name] if outcome == OK)
        return rows[max(0, math.ceil(len(rows) * percent / 100) - 1)] if rows else math.inf

    def lines(self) -> list[dict[str, Any]]:
        return [
            {
                "做什么": name,
                "次数": len(rows),
                "没成": self.failed(name),
                "中间值": round(self.at(name, 50), 3),
                "95%": round(self.at(name), 3),
                "最慢": round(self.at(name, 100), 3),
            }
            for name, rows in self._rows.items()
        ]


@dataclass
class Sample:
    at: float
    memory: int = 0
    disk: int = 0
    load: float = 0
    pods: dict[str, tuple[int, int]] = field(default_factory=dict)
    states: dict[str, tuple[str, str]] = field(default_factory=dict)


class Server:
    def __init__(self, config: Config, quiet: tuple[str, ...] = ()) -> None:
        self.samples: list[Sample] = []
        self.trouble = ""
        self._quiet = quiet
        self._ready = threading.Event()
        command = [config.server_shell, "bash -s"]
        self._shell = subprocess.Popen(
            command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True
        )
        assert self._shell.stdin
        self._shell.stdin.write(WATCH)
        self._shell.stdin.close()
        threading.Thread(target=self._read, daemon=True).start()
        assert self._ready.wait(60), "一分钟都没有看到服务器的状态"

    def _read(self) -> None:
        now = Sample(time.time())
        assert self._shell.stdout
        for line in self._shell.stdout:
            kind, *rest = line.split()
            if kind == "memory":
                now.memory = int(rest[0])
            elif kind == "disk":
                now.disk = int(rest[0])
            elif kind == "load":
                now.load = float(rest[0])
            elif kind == "pod":
                now.pods[rest[0]] = (int(rest[1]), int(rest[2]))
            elif kind == "state":
                now.states[rest[0]] = (rest[1], rest[2])
            elif kind == "end":
                self.samples.append(now)
                self._judge(now)
                self._ready.set()
                now = Sample(time.time())

    def _judge(self, now: Sample) -> None:
        if now.memory < FREE_MB:
            self.trouble = self.trouble or f"可用内存只剩 {now.memory} MB"
        if now.disk >= DISK_PERCENT:
            self.trouble = self.trouble or f"磁盘用了 {now.disk}%"
        for pod, (_, restarts) in self.samples[0].states.items():
            later = now.states.get(pod)
            if later and later[1] != restarts and not pod.startswith(self._quiet or ("-",)):
                self.trouble = self.trouble or f"{pod} 重启了"

    @property
    def fine(self) -> bool:
        return not self.trouble

    def since(self, began: float) -> list[Sample]:
        return [s for s in self.samples if s.at >= began] or self.samples[-1:]

    def peak(self, prefix: str, began: float = 0) -> dict[str, int]:
        totals = [
            [use for pod, use in s.pods.items() if pod.startswith(prefix)]
            for s in self.since(began)
        ]
        cpu = max((sum(c for c, _ in t) for t in totals), default=0)
        return {"处理器 m": cpu, "内存 MB": max((sum(m for _, m in t) for t in totals), default=0)}

    def summary(self, began: float = 0) -> dict[str, Any]:
        rows = self.since(began)
        return {
            "可用内存最少 MB": min(s.memory for s in rows),
            "磁盘最多 %": max(s.disk for s in rows),
            "负载最高": max(s.load for s in rows),
            "出过事": self.trouble,
        }

    def close(self) -> None:
        self._shell.terminate()
        self._shell.wait(10)


def lane(name: str, people: list[Api], rounds: list[list[dict[str, Any]]], **more: Any) -> Any:
    given = {"name": name, "people": [p.head for p in people] or [{}], "rounds": rounds}
    return given | {"workers": len(people)} | more


def press(
    cluster: Cluster, stats: Stats, *lanes: dict[str, Any], stubborn: bool = False
) -> dict[str, Any]:
    host = cluster.config.base_url.split("://")[1]
    given = {"host": host, "lanes": list(lanes), "stubborn": stubborn}
    found = json.loads(cluster.pressing(PRESS.read_text(), json.dumps(given))())
    for tier, name, _, seconds, outcome in found["rows"]:
        stats.add(f"{tier} {name}", seconds, outcome)
    return {
        "加压程序占处理器": found["cpu"],
        "提前停了": found["stopped"],
        "报错的说法": dict(Counter(found["says"]).most_common(5)),
    }


@contextmanager
def meanwhile(
    cluster: Cluster, stats: Stats, api: Api, lanes: Callable[[], list[dict[str, Any]]]
) -> Iterator[None]:
    over = threading.Event()

    def keep_pressing() -> None:
        while not over.is_set():
            api.get("/uc/api/v1/auth/me")
            press(cluster, stats, *lanes())

    pressing = threading.Thread(target=keep_pressing)
    pressing.start()
    try:
        yield
    finally:
        over.set()
        pressing.join()


def spread(calls: Sequence[Callable[[], Any]], within_s: float) -> list[Any]:
    began = time.monotonic()

    def go(number: int) -> Any:
        time.sleep(max(0.0, began + within_s * number / len(calls) - time.monotonic()))
        return calls[number]()

    with ThreadPoolExecutor(len(calls)) as pool:
        return list(pool.map(go, range(len(calls))))


def steady(
    workers: int, seconds: float, call: Callable[[int], Any], going: Callable[[], bool]
) -> int:
    ends = time.monotonic() + seconds

    def go(number: int) -> int:
        done = 0
        while time.monotonic() < ends and going():
            call(number * 1_000_000 + done)
            done += 1
        return done

    with ThreadPoolExecutor(workers) as pool:
        return sum(pool.map(go, range(workers)))


def crowd(
    config: Config, label: str, admin: str, count: int, roles: dict[str, str]
) -> tuple[Company, list[Person]]:
    company = Company.load(config.company_file(label))
    file = Path(config.work_dir) / f"crowd-{label}.json"
    known = json.loads(file.read_text()) if file.exists() else []
    people = [Person(**p) for p in known]
    if len(people) < count:
        api = sign_in(config, company, admin)
        dept = root_dept(api)["id"]

        def hire(number: int) -> Person:
            account = f"crowd{number:04d}"
            body = {"name": f"压测{number:04d}", "account": account, "dept_id": dept}
            made = api.post("/uc/api/v1/users", body | {"email": f"{account}@example.com"})
            password = new_password()
            first = Api(config.base_url, company.code, account, made["temp_password"])
            change = {"old_password": made["temp_password"], "new_password": password}
            first.post("/uc/api/v1/auth/password", change)
            first.close()
            return Person(account, password, made["user"]["id"])

        with ThreadPoolExecutor(4) as pool:
            fresh = list(pool.map(hire, range(len(people), count)))
        for app, role in roles.items():
            subjects = [{"type": "user", "id": p.id} for p in fresh]
            body = {"kind": "role", "target_ids": [role_id(api, app, role)], "include_sub": False}
            api.post("/uc/api/v1/grants", body | {"subjects": subjects})
        api.close()
        people += fresh
        file.touch(mode=0o600)
        file.write_text(json.dumps([vars(p) for p in people], ensure_ascii=False))
    return company, people[:count]


def keep(folder: Path, case: str, found: dict[str, Any]) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    text = json.dumps(found, ensure_ascii=False, indent=1, default=str)
    (folder / f"{case}.json").write_text(text)
    print(text)
