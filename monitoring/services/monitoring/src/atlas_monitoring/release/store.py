"""规则文件写到哪、怎么检查。两样都可以换成替身（测试）。"""

from __future__ import annotations

import asyncio
import tempfile
from pathlib import Path
from typing import Protocol

from atlas_kube import KubeApi, KubeError

from ..errors import Invalid, Unavailable

__all__ = ["ConfigMapStore", "Promtool", "RuleChecker", "RuleStore"]

CHECK_TIMEOUT_S = 20


class RuleChecker(Protocol):
    async def check(self, text: str) -> None: ...


class RuleStore(Protocol):
    async def write(self, text: str) -> None: ...

    async def aclose(self) -> None: ...


class Promtool:
    """和 Prometheus 同一个版本的检查工具：它说能用，Prometheus 才加载得了。

    ★ 整份文件一起检查：一条写坏了，Prometheus 会整份都不加载，别的告警也跟着没了。
    """

    def __init__(self, binary: str) -> None:
        self._binary = binary

    async def check(self, text: str) -> None:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "rules.yaml"
            path.write_text(text, encoding="utf-8")
            try:
                process = await asyncio.create_subprocess_exec(
                    self._binary,
                    "check",
                    "rules",
                    str(path),
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.STDOUT,
                )
            except OSError as exc:
                raise Unavailable("PROMTOOL_MISSING", "没有 promtool，规则没法检查") from exc
            try:
                output, _ = await asyncio.wait_for(process.communicate(), CHECK_TIMEOUT_S)
            except TimeoutError as exc:
                process.kill()
                raise Unavailable("PROMTOOL_MISSING", "promtool 一直没有检查完") from exc
        if process.returncode:
            said = output.decode(errors="replace").replace(str(path), "规则文件").strip()
            raise Invalid("RULES_REFUSED", f"规则检查没通过：{said[:500]}")


class ConfigMapStore:
    """写进 K8s 的一份 ConfigMap，Prometheus 挂着它，变了就重新加载。

    ★ 只改内容，不新建：ConfigMap 由部署建好，本服务的权限只有改这一个，碰不到基础规则。
    """

    def __init__(self, namespace: str, name: str, file: str, api: KubeApi | None = None) -> None:
        self._path = f"/api/v1/namespaces/{namespace}/configmaps/{name}"
        self._file = file
        self._api = api

    async def write(self, text: str) -> None:
        try:
            if self._api is None:
                self._api = KubeApi.in_cluster()
            await self._api.merge_patch(self._path, {"data": {self._file: text}})
        except KubeError as exc:
            raise Unavailable("RULES_UNWRITABLE", f"规则文件写不进 K8s：{exc}") from exc

    async def aclose(self) -> None:
        if self._api is not None:
            await self._api.aclose()
