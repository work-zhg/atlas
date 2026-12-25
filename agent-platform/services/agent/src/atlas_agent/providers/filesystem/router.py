from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from typing import TYPE_CHECKING, TypeVar

import httpx

from ...sandbox.base.execution.values import SandboxGone
from .stores import FileStore, ObjectStoreFiles, SandboxFiles

if TYPE_CHECKING:
    from ...sandbox.base.execution.ports import SandboxExec
    from ...sandbox.native import NativeSandboxService, WorkspaceRef
    from ...sandbox.provisioning.model import SandboxRef

__all__ = ["StoreRouter", "WorkspaceRouting"]

logger = logging.getLogger(__name__)
T = TypeVar("T")


class WorkspaceRouting:
    def __init__(self, native: NativeSandboxService, exec: SandboxExec, ws: WorkspaceRef) -> None:
        self._native = native
        self._exec = exec
        self._ws = ws

    async def current(self) -> SandboxRef | None:
        if self._ws.exclusive:
            return await self._native.current(self._ws)
        return await self._native.current_of_user(self._ws)

    async def store(self, ref: SandboxRef, *, activity: bool = True) -> SandboxFiles:
        files = await self._exec.open_files(ref.sandbox_uuid, activity=activity)
        return SandboxFiles(files, self._ws.layout())

    async def gone(self, ref: SandboxRef) -> bool:
        return await self._native.confirm_gone(self._ws, ref)


class StoreRouter:
    def __init__(self, direct: ObjectStoreFiles, sandbox: WorkspaceRouting | None) -> None:
        self.direct = direct
        self._sandbox = sandbox

    async def run(
        self,
        fn: Callable[[FileStore], T],
        *,
        refuse: Callable[[str], T] | None,
    ) -> T:
        routing = self._sandbox
        ref = await routing.current() if routing is not None else None
        if routing is None or ref is None:
            return await asyncio.to_thread(fn, self.direct)
        try:
            store = await routing.store(ref, activity=refuse is not None)
        except SandboxGone:
            await routing.gone(ref)
            return await asyncio.to_thread(fn, self.direct)
        try:
            return await asyncio.to_thread(fn, store)
        except httpx.HTTPError as exc:
            if await routing.gone(ref):
                logger.info("沙箱 %s 已不在，工作区改走对象存储：%s", ref.sandbox_uuid, exc)
                return await asyncio.to_thread(fn, self.direct)
            if refuse is None:
                logger.warning("沙箱 %s 不响应，这次读降级到对象存储：%s", ref.sandbox_uuid, exc)
                return await asyncio.to_thread(fn, self.direct)
            return refuse("文件暂时不可写：沙箱没有响应，请稍后重试")
        finally:
            store.close()
