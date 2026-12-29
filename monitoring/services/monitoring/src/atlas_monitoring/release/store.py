from __future__ import annotations

import asyncio
import tempfile
from pathlib import Path
from typing import Protocol

from atlas_kube import KubeApi, KubeError

from ..errors import Invalid, Unavailable
from ..i18n import t

__all__ = ["ConfigMapStore", "Promtool", "RuleChecker", "RuleStore"]

CHECK_TIMEOUT_S = 20


class RuleChecker(Protocol):
    async def check(self, text: str) -> None: ...


class RuleStore(Protocol):
    async def write(self, text: str) -> None: ...

    async def aclose(self) -> None: ...


class Promtool:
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
                raise Unavailable("PROMTOOL_MISSING", t("release.noPromtool")) from exc
            try:
                output, _ = await asyncio.wait_for(process.communicate(), CHECK_TIMEOUT_S)
            except TimeoutError as exc:
                process.kill()
                raise Unavailable("PROMTOOL_MISSING", t("release.promtoolTimeout")) from exc
        if process.returncode:
            said = output.decode(errors="replace").replace(str(path), "rules.yaml").strip()
            raise Invalid("RULES_REFUSED", t("release.refused", said=said[:500]))


class ConfigMapStore:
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
            raise Unavailable("RULES_UNWRITABLE", t("release.unwritable", exc=exc)) from exc

    async def aclose(self) -> None:
        if self._api is not None:
            await self._api.aclose()
