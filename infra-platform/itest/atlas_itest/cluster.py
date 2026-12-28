from __future__ import annotations

import subprocess
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass

from .config import Config

KUBECTL = "export KUBECONFIG=/etc/kubernetes/admin.conf; kubectl"
SYSTEM = "atlas-system"


@dataclass(frozen=True)
class Cluster:
    config: Config

    def kubectl(self, command: str, text: str = "") -> str:
        done = subprocess.run(
            [self.config.server_shell, f"{KUBECTL} {command}"],
            input=text,
            capture_output=True,
            text=True,
            check=True,
        )
        return done.stdout.strip()

    def pressing(self, script: str, given: str) -> Callable[[], str]:
        place = f"/tmp/itest-press-{time.time_ns()}.py"
        put = [self.config.server_shell, f"umask 077; cat > {place}"]
        subprocess.run(put, input=script, text=True, check=True)
        command = f"python3 -I {place}; code=$?; rm -f {place}; exit $code"
        running = subprocess.Popen(
            [self.config.server_shell, command],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
        )
        assert running.stdin
        running.stdin.write(given)
        running.stdin.close()

        def result() -> str:
            assert running.stdout
            text = running.stdout.read()
            assert running.wait() == 0, "加压的程序没有正常结束"
            return text

        return result

    def address(self, name: str, namespace: str = SYSTEM) -> str:
        return self.kubectl(f"-n {namespace} get service {name} -o jsonpath='{{.spec.clusterIP}}'")

    def psql(self, database: str, statement: str) -> str:
        command = f"-n atlas-infra exec -i postgres-0 -- psql -U atlas -d {database} -qtA"
        return self.kubectl(f"{command} -v ON_ERROR_STOP=1", statement)

    def redis_links(self) -> int:
        opened = "cat /proc/net/tcp /proc/net/tcp6 | awk '\\''$4 == \"01\"'\\'' | wc -l"
        return int(self.kubectl(f"-n atlas-infra exec redis-0 -- sh -c '{opened}'"))

    def replicas(self, name: str, namespace: str = SYSTEM) -> int:
        kept = self.kubectl(
            f"-n {namespace} get deployment {name} -o jsonpath='{{.spec.replicas}}'"
        )
        return int(kept)

    def scale(self, name: str, count: int, namespace: str = SYSTEM) -> None:
        self.kubectl(f"-n {namespace} scale deployment {name} --replicas={count}")
        self.kubectl(f"-n {namespace} rollout status deployment {name} --timeout=300s")
        if not count:
            self.kubectl(f"-n {namespace} wait --for=delete pod -l app={name} --timeout=120s")

    @contextmanager
    def stopped(self, name: str, namespace: str = SYSTEM) -> Iterator[None]:
        before = self.replicas(name, namespace)
        assert before, f"{name} 本来就是停着的"
        try:
            self.scale(name, 0, namespace)
            yield
        finally:
            self.scale(name, before, namespace)
