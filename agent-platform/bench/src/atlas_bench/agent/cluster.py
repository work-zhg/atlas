from __future__ import annotations

import asyncio
import hashlib
import json
import re
import shlex
import uuid
from collections.abc import Awaitable, Callable

from ..settings import BenchSettings

__all__ = ["ClusterError", "ClusterOps", "Runner"]

Runner = Callable[[list[str], str | None, float], Awaitable[str]]

_CONTAINER_ID = re.compile(r"^[a-z]+://([0-9a-f]{12,})$")


class ClusterError(RuntimeError):
    pass


async def _run(argv: list[str], stdin: str | None, timeout: float) -> str:
    proc = await asyncio.create_subprocess_exec(
        *argv,
        stdin=asyncio.subprocess.PIPE if stdin is not None else asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        out, err = await asyncio.wait_for(
            proc.communicate(stdin.encode() if stdin is not None else None), timeout=timeout
        )
    except TimeoutError as exc:
        proc.kill()
        raise ClusterError(f"{argv[0]} 超过 {timeout:.0f}s：{shlex.join(argv)}") from exc
    if proc.returncode != 0:
        raise ClusterError(f"{shlex.join(argv)} → {proc.returncode}：{err.decode()[-500:]}")
    return out.decode()


_KILL_CLI = r"""
import os, signal, sys
session = sys.argv[1]

def cmdline(pid):
    try:
        with open(f"/proc/{pid}/cmdline", "rb") as f:
            return f.read().replace(b"\0", b" ").decode(errors="replace").strip()
    except OSError:
        return ""

def parent(pid):
    try:
        with open(f"/proc/{pid}/stat") as f:
            return int(f.read().rsplit(")", 1)[1].split()[1])
    except (OSError, IndexError, ValueError):
        return -1

pids = [int(d) for d in os.listdir("/proc") if d.isdigit()]
pidfile = f"/tmp/atlas-bridge/{session}.pid"
if os.path.exists(pidfile):
    bridge = int(open(pidfile).read().strip())
else:
    found = [p for p in pids if "atlas_bridge" in cmdline(p)]
    if len(found) != 1:
        sys.exit(f"找不到会话 {session} 的 bridge：{found}")
    bridge = found[0]
kids = [p for p in pids if parent(p) == bridge]
if not kids:
    sys.exit(f"bridge {bridge} 没有子进程：CLI 不在跑")
for p in kids:
    os.kill(p, signal.SIGKILL)
print(" ".join(f"{p}={cmdline(p)[:60] or '?'}" for p in kids))
"""

_BRIDGE_ALIVE = (
    'd=/tmp/atlas-bridge; f="$d/$1.pid"; '
    'if [ ! -d "$d" ]; then echo legacy; '
    'elif [ -f "$f" ] && kill -0 "$(cat "$f")" 2>/dev/null; then echo alive; '
    "else echo gone; fi"
)


class ClusterOps:
    def __init__(self, settings: BenchSettings, *, run: Runner = _run) -> None:
        self._s = settings
        self._run = run
        self._ns: dict[str, str] = {}

    async def _kubectl(self, *args: str, stdin: str | None = None, timeout: float = 60) -> str:
        return await self._run(["kubectl", *args], stdin, timeout)

    async def _ssh(self, script: str, timeout: float = 30) -> str:
        argv = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=5", self._s.ssh_target, script]
        return await self._run(argv, None, timeout)

    async def server_pods(self) -> list[str]:
        out = await self._kubectl(
            "-n", self._s.k8s_server_namespace, "get", "pods",
            "-l", f"app={self._s.k8s_server_deployment}",
            "--field-selector=status.phase=Running", "-o", "json",
        )  # fmt: skip
        items = json.loads(out).get("items") or []
        return sorted(
            p["metadata"]["name"] for p in items if not p["metadata"].get("deletionTimestamp")
        )

    async def owner_pod(self, run_id: str) -> str:
        pods = await self.server_pods()
        if not pods:
            raise ClusterError("没有正在运行的 server Pod")
        if len(pods) == 1:
            return pods[0]
        rid = str(uuid.UUID(run_id))
        sql = f"select coalesce(owner, '') from run where run_uuid = '{rid}'"
        out = await self._kubectl(
            "-n", self._s.k8s_db_namespace, "exec", self._s.k8s_db_target, "--",
            "psql", "-U", self._s.db_user, "-d", self._s.db_name, "-tAc", sql,
        )  # fmt: skip
        owner = out.strip()
        for pod in pods:
            if owner.startswith(f"{pod}-"):
                return pod
        raise ClusterError(f"run {rid} 的持有实例 {owner!r} 不在运行中的 Pod 里：{pods}")

    async def rollout_restart(self) -> None:
        await self._kubectl(
            "-n", self._s.k8s_server_namespace, "rollout", "restart",
            f"deployment/{self._s.k8s_server_deployment}",
        )  # fmt: skip

    async def _host_pid(self, namespace: str, pod: str) -> str:
        out = await self._kubectl(
            "-n", namespace, "get", "pod", pod,
            "-o", "jsonpath={.status.containerStatuses[0].containerID}",
        )  # fmt: skip
        cid = out.strip()
        m = _CONTAINER_ID.match(cid)
        if not m:
            raise ClusterError(f"取不到 {pod} 的容器 id：{cid!r}")
        pid = (
            await self._ssh(
                "crictl inspect --output go-template --template '{{.info.pid}}' "
                + shlex.quote(m.group(1))
            )
        ).strip()
        if not pid.isdigit():
            raise ClusterError(f"取不到 {pod} 在节点上的进程号：{pid!r}")
        return pid

    async def pause(self, pod: str) -> None:
        pid = await self._host_pid(self._s.k8s_server_namespace, pod)
        await self._ssh(f"kill -STOP {pid}")

    async def resume(self, pod: str) -> None:
        pid = await self._host_pid(self._s.k8s_server_namespace, pod)
        await self._ssh(f"kill -CONT {pid}")

    async def _kill_pod(self, namespace: str, pod: str) -> None:
        await self._kubectl(
            "-n", namespace, "delete", "pod", pod, "--grace-period=0", "--force", "--wait=false"
        )

    def _sandbox_namespaces(self) -> tuple[str, str]:
        return self._s.k8s_sandbox_namespace, self._s.k8s_cli_namespace

    async def _namespace_of(self, pod: str) -> str | None:
        if pod in self._ns:
            return self._ns[pod]
        for ns in self._sandbox_namespaces():
            if await self._pod_in(ns, pod):
                self._ns[pod] = ns
                return ns
        return None

    async def _pod_in(self, ns: str, pod: str) -> bool:
        out = await self._kubectl("-n", ns, "get", "pod", pod, "--ignore-not-found", "-o", "name")
        return bool(out.strip())

    async def _sandbox_ns(self, pod: str) -> str:
        ns = await self._namespace_of(pod)
        if ns is None:
            raise ClusterError(f"沙箱 Pod {pod} 不在 {'、'.join(self._sandbox_namespaces())} 里")
        return ns

    async def kill_server(self, pod: str) -> None:
        await self._kill_pod(self._s.k8s_server_namespace, pod)

    async def delete_sandbox(self, pod: str, *, graceful: bool = False) -> None:
        ns = await self._sandbox_ns(pod)
        if graceful:
            await self._kubectl("-n", ns, "delete", "pod", pod, "--wait=false")
        else:
            await self._kill_pod(ns, pod)

    async def sandbox_exists(self, pod: str) -> bool:
        for ns in self._sandbox_namespaces():
            if await self._pod_in(ns, pod):
                return True
        return False

    async def kill_cli(self, pod: str, session: str) -> str:
        ns = await self._sandbox_ns(pod)
        out = await self._kubectl(
            "-n", ns, "exec", pod, "-c", self._s.k8s_sandbox_container, "--",
            "python3", "-c", _KILL_CLI, session,
        )  # fmt: skip
        return out.strip()

    async def cli_session_alive(self, pod: str, session: str) -> bool:
        ns = await self._namespace_of(pod)
        if ns is None:
            return False
        try:
            out = await self._kubectl(
                "-n", ns, "exec", pod, "-c", self._s.k8s_sandbox_container, "--",
                "sh", "-c", _BRIDGE_ALIVE, "sh", session,
            )  # fmt: skip
        except ClusterError:
            if not await self.sandbox_exists(pod):
                return False
            raise
        return out.strip() in ("alive", "legacy")

    async def pods_with_image(self, image: str) -> list[str]:
        out = await self._kubectl("-n", self._s.k8s_cli_namespace, "get", "pods", "-o", "json")
        names = []
        for p in json.loads(out).get("items") or []:
            images = [c.get("image", "") for c in p.get("spec", {}).get("containers") or []]
            if any(i == image or i.endswith("/" + image) for i in images):
                names.append(p["metadata"]["name"])
        return sorted(names)

    async def block(self, pod: str) -> str:
        ns = await self._sandbox_ns(pod)
        labels = json.loads(
            await self._kubectl("-n", ns, "get", "pod", pod, "-o", "jsonpath={.metadata.labels}")
            or "{}"
        )
        sandbox = labels.get("atlas.sandbox")
        if not sandbox:
            raise ClusterError(f"沙箱 Pod {pod} 没有 atlas.sandbox 标签")
        name = f"bench-block-{hashlib.sha1(pod.encode()).hexdigest()[:12]}"
        policy = {
            "apiVersion": "networking.k8s.io/v1",
            "kind": "NetworkPolicy",
            "metadata": {"name": name, "namespace": ns, "labels": {"atlas.bench": "fault"}},
            "spec": {"podSelector": {"matchLabels": {"atlas.sandbox": sandbox}},
                     "policyTypes": ["Ingress"]},
        }  # fmt: skip
        await self._kubectl("apply", "-f", "-", stdin=json.dumps(policy))
        return f"{ns}/{name}"

    async def unblock(self, name: str) -> None:
        ns, _, policy = name.rpartition("/")
        await self._kubectl(
            "-n", ns or self._s.k8s_sandbox_namespace, "delete", "networkpolicy", policy,
            "--ignore-not-found",
        )  # fmt: skip

    async def replicas(self) -> int:
        out = await self._kubectl(
            "-n", self._s.k8s_opensandbox_namespace, "get",
            f"deployment/{self._s.k8s_lifecycle_deployment}", "-o", "jsonpath={.spec.replicas}",
        )  # fmt: skip
        return int(out.strip() or 0)

    async def scale(self, replicas: int) -> None:
        target = f"deployment/{self._s.k8s_lifecycle_deployment}"
        ns = self._s.k8s_opensandbox_namespace
        await self._kubectl("-n", ns, "scale", target, f"--replicas={int(replicas)}")
        if replicas > 0:
            await self._kubectl(
                "-n", ns, "rollout", "status", target, "--timeout=180s", timeout=200
            )

    async def clear_stale_faults(self) -> int:
        cleared = 0
        for ns in self._sandbox_namespaces():
            out = await self._kubectl(
                "-n", ns, "delete", "networkpolicy", "-l", "atlas.bench=fault", "-o", "name"
            )
            cleared += sum(1 for line in out.splitlines() if line.startswith("networkpolicy"))
        return cleared
