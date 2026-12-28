from __future__ import annotations

import base64
import json
import subprocess
from collections.abc import Iterator
from contextlib import AbstractContextManager, contextmanager
from dataclasses import dataclass, field

from atlas_itest.api import Api
from atlas_itest.cluster import KUBECTL, Cluster

HOST = "itest-db.atlas-itest.svc.cluster.local"
DATABASE = "itest"
SETTING = "/opscenter/api/systems/report/proxy/configs"
ALLOWED = "conn.allowed_networks"
SPACE, NAME = "atlas-itest", "itest-db"
PSQL = (
    f"-n {SPACE} exec -i deploy/{NAME} --"
    f" psql -q -U postgres -d {DATABASE} -v ON_ERROR_STOP=1 -At -F '|'"
)
RUNNING = """
SELECT count(*) FROM pg_stat_activity
WHERE usename = 'reader' AND state = 'active' AND query LIKE '%{table}%'
"""


@dataclass
class Samples:
    seen: list[int] = field(default_factory=list)


@dataclass
class Warehouse:
    cluster: Cluster
    passwords: dict[str, str] = field(repr=False, default_factory=dict)

    def load(self) -> None:
        kept = json.loads(self.cluster.kubectl(f"-n {SPACE} get secret {NAME} -o json"))["data"]
        self.passwords = {who: base64.b64decode(kept[who]).decode() for who in ("reader", "writer")}

    def address(self) -> str:
        ask = f"-n {SPACE} get service {NAME} -o jsonpath='{{.spec.clusterIP}}'"
        return self.cluster.kubectl(ask)

    def sql(self, text: str) -> list[list[str]]:
        return [line.split("|") for line in self.cluster.kubectl(PSQL, text).splitlines()]

    def number(self, text: str) -> float:
        return float(self.sql(text)[0][0])

    def running(self, table: str) -> int:
        return int(self.number(RUNNING.format(table=table)))

    @contextmanager
    def sampling(self, table: str, seconds: int) -> Iterator[Samples]:
        watch = f"{RUNNING.format(table=table).strip()} \\watch i=0.3 c={int(seconds / 0.3)}\n"
        made = Samples()
        work = subprocess.Popen(
            [self.cluster.config.server_shell, f"{KUBECTL} {PSQL}"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
        )
        assert work.stdin
        work.stdin.write(watch)
        work.stdin.flush()
        yield made
        out, _ = work.communicate()
        made.seen = [int(line) for line in out.splitlines() if line.strip().isdigit()]

    def stopped(self) -> AbstractContextManager[None]:
        return self.cluster.stopped(NAME, SPACE)


@contextmanager
def reachable(ops: Api, address: str) -> Iterator[None]:
    mine = f"{address}/32"
    before = ops.get(f"{SETTING}/{ALLOWED}")
    kept = [n for n in before["value"] or [] if n != mine]
    note = "集成测试：临时放开测试数据库的地址"
    opened = {"value": [*kept, mine], "expected_version": before["version"], "note": note}
    ops.put(f"{SETTING}/{ALLOWED}", opened)
    try:
        yield
    finally:
        now = ops.get(f"{SETTING}/{ALLOWED}")
        left = [n for n in now["value"] if n != mine]
        note = "集成测试：去掉测试数据库的地址"
        closed = {"value": left, "expected_version": now["version"], "note": note}
        ops.put(f"{SETTING}/{ALLOWED}", closed)
        assert ops.get(f"{SETTING}/{ALLOWED}")["value"] == kept
