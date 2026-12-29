from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from atlas_kube import KubeError, KubeNamespace

from ..i18n import t
from .spec import SyncJobSpec

__all__ = ["PodPhase", "PodStatus", "PodTemplate", "SyncPods"]

_LABELS = {"app": "atlas-sync"}
_CONFIG_DIR = "/etc/atlas-sync"
_CONFIG_FILE = "job.json"
_LOG_LINES = 60
_USER = 10001


class PodPhase(StrEnum):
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
    reason: str = ""


@dataclass(frozen=True)
class PodTemplate:
    image: str
    memory_mb: int


class SyncPods:
    def __init__(self, kube: KubeNamespace, template: Callable[[], PodTemplate]) -> None:
        self._kube = kube
        self._template = template

    async def launch(self, name: str, spec: SyncJobSpec) -> None:
        try:
            pod = (await self._kube.call("POST", "pods", body=self._pod(name))).json()
        except KubeError as exc:
            if exc.status != 409:
                raise
            pod = (await self._kube.call("GET", f"pods/{name}")).json()
        secret = {
            "apiVersion": "v1",
            "kind": "Secret",
            "metadata": {
                "name": name,
                "labels": _LABELS,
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
        try:
            text = (
                await self._kube.call("GET", f"pods/{name}/log", tailLines=str(_LOG_LINES))
            ).text
        except KubeError as exc:
            return t("pod.logFailed", exc=exc)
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
