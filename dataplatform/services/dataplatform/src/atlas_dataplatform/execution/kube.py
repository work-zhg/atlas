"""SyncPods：和 Kubernetes 打交道的唯一地方。

一次同步一个 Pod，跑完就删。Pod 名由运行编号和尝试号拼成，重复起会被 K8s 拒绝。密码只在这一次的
Secret 里，挂在 Pod 名下，Pod 一删它跟着没。
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from atlas_kube import KubeError, KubeNamespace

from .spec import SyncJobSpec

__all__ = ["PodPhase", "PodStatus", "PodTemplate", "SyncPods"]

_LABELS = {"app": "atlas-sync"}
_CONFIG_DIR = "/etc/atlas-sync"
_CONFIG_FILE = "job.json"
_LOG_LINES = 60
#: 镜像里跑 SeaTunnel 的用户（docker/seatunnel/Dockerfile）
_USER = 10001


class PodPhase(StrEnum):
    #: 没有这个 Pod：没起过，或已经删了
    GONE = "gone"
    PENDING = "pending"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"


_PHASES = {
    "Pending": PodPhase.PENDING,
    "Running": PodPhase.RUNNING,
    "Succeeded": PodPhase.SUCCEEDED,
    "Failed": PodPhase.FAILED,
}


@dataclass(frozen=True)
class PodStatus:
    phase: PodPhase
    #: 起不来的原因：镜像拉不下来、没有节点放得下
    reason: str = ""


@dataclass(frozen=True)
class PodTemplate:
    image: str
    memory_mb: int


class SyncPods:
    def __init__(self, kube: KubeNamespace, template: Callable[[], PodTemplate]) -> None:
        """template：每次现取，运营中心改了镜像、内存，下一个 Pod 就生效。"""
        self._kube = kube
        self._template = template

    async def launch(self, name: str, spec: SyncJobSpec) -> None:
        try:
            pod = (await self._kube.call("POST", "pods", body=self._pod(name))).json()
        except KubeError as exc:
            if exc.status != 409:
                raise
            # 上一次起完、还没建好 Secret 就断了
            pod = (await self._kube.call("GET", f"pods/{name}")).json()
        secret = {
            "apiVersion": "v1",
            "kind": "Secret",
            "metadata": {
                "name": name,
                "labels": _LABELS,
                # 挂在 Pod 名下：Pod 一删，Kubernetes 跟着删它
                "ownerReferences": [
                    {
                        "apiVersion": "v1",
                        "kind": "Pod",
                        "name": name,
                        "uid": pod["metadata"]["uid"],
                    }
                ],
            },
            "stringData": {_CONFIG_FILE: spec.to_seatunnel()},
        }
        try:
            await self._kube.call("POST", "secrets", body=secret)
        except KubeError as exc:
            if exc.status != 409:
                raise

    def _pod(self, name: str) -> dict[str, Any]:
        template = self._template()
        memory = f"{template.memory_mb}Mi"
        return {
            "apiVersion": "v1",
            "kind": "Pod",
            "metadata": {"name": name, "labels": _LABELS},
            "spec": {
                "restartPolicy": "Never",
                # 它拿着业务库的账号，不需要碰 Kubernetes
                "automountServiceAccountToken": False,
                "enableServiceLinks": False,
                "securityContext": {
                    "runAsNonRoot": True,
                    "runAsUser": _USER,
                    "fsGroup": _USER,
                    "seccompProfile": {"type": "RuntimeDefault"},
                },
                "containers": [
                    {
                        "name": "seatunnel",
                        "image": template.image,
                        "imagePullPolicy": "IfNotPresent",
                        "args": ["--config", f"{_CONFIG_DIR}/{_CONFIG_FILE}", "-m", "local"],
                        "env": [
                            # 时刻都按世界标准时间算
                            {"name": "TZ", "value": "UTC"},
                            {"name": "SYNC_HEAP_MB", "value": str(template.memory_mb * 6 // 10)},
                        ],
                        "resources": {
                            "requests": {"cpu": "100m", "memory": memory},
                            "limits": {"memory": memory},
                        },
                        "securityContext": {
                            "allowPrivilegeEscalation": False,
                            "capabilities": {"drop": ["ALL"]},
                        },
                        "volumeMounts": [
                            {"name": "job", "mountPath": _CONFIG_DIR, "readOnly": True}
                        ],
                    }
                ],
                "volumes": [{"name": "job", "secret": {"secretName": name}}],
            },
        }

    async def status(self, name: str) -> PodStatus:
        try:
            pod = (await self._kube.call("GET", f"pods/{name}")).json()
        except KubeError as exc:
            if exc.status == 404:
                return PodStatus(PodPhase.GONE)
            raise
        status = pod.get("status") or {}
        phase = _PHASES.get(status.get("phase", ""), PodPhase.PENDING)
        reasons = [
            w["reason"] + (f"（{w['message']}）" if w.get("message") else "")
            for c in status.get("containerStatuses") or []
            if (w := (c.get("state") or {}).get("waiting")) and w.get("reason")
        ] or [
            c.get("message") or c.get("reason") or ""
            for c in status.get("conditions") or []
            if c.get("status") == "False" and phase is PodPhase.PENDING
        ]
        return PodStatus(phase, reasons[0] if reasons else "")

    async def tail(self, name: str, secrets: tuple[str, ...] = ()) -> str:
        """最后几行日志，密码抹掉。"""
        try:
            text = (
                await self._kube.call("GET", f"pods/{name}/log", tailLines=str(_LOG_LINES))
            ).text
        except KubeError as exc:
            return f"（日志读不到：{exc}）"
        for secret in secrets:
            text = text.replace(secret, "***")
        return text

    async def remove(self, name: str) -> None:
        try:
            await self._kube.call("DELETE", f"pods/{name}", gracePeriodSeconds="0")
        except KubeError as exc:
            if exc.status != 404:
                raise

    async def names(self) -> list[str]:
        selector = ",".join(f"{k}={v}" for k, v in _LABELS.items())
        items = (await self._kube.call("GET", "pods", labelSelector=selector)).json()["items"]
        return [i["metadata"]["name"] for i in items]
