"""每次操作选底层（c4-model/agent/code-workspace.html · StoreRouter）。

    这个人的原生沙箱 READY → 经沙箱；否则直连对象存储。所有路径都在同一个挂载（/data）下，不分目录。
    一个会话一个沙箱的（以数字员工为权限）只看本会话的：别的会话的沙箱没挂本会话的 /space。

★ 选路看这个人的沙箱，不只看本会话的：沙箱把整个 {user}/ 挂在 /data，用 s3fs，有目录和属性缓存。
  它在跑时绕过它直写对象存储，沙箱里的进程可能好一阵都看不到，同一个文件还会有两个写入方互相覆盖。
★ 经沙箱失败时先确认沙箱还在不在：确实不在了，这一次改走对象存储重试，模型无感；还在、问不到
  就不悄悄换写入方 —— 写报错；读降级到对象存储（读不会多出一个写入方，比让一次读失败好）。
★ 文件操作不会触发建沙箱：没有运行中的沙箱就走对象存储（多数会话一直是这样）。
★ 活动不在这里记：打开文件会话时基座的沙箱内执行顺带记一次（原先要工作区回头通知原生沙箱）。
  只有写算活动：读不需要沙箱活着，算进去的话人开着会话页沙箱就一直回收不了。
"""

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
    """原生沙箱这一侧：这个人现在有没有 READY 的沙箱、确认沙箱是否还在、打开沙箱里的文件会话。"""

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
        """请求失败后问一句：沙箱确实不在了就去掉记录（返回 True），之后走对象存储。"""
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
        """选一个底层，在线程里跑同步的 fn（boto3、execd 的文件 API 都是同步的）。

        refuse：写操作给出「不可写」的结果；读操作给 None —— 沙箱不响应时降级到对象存储。
        """
        routing = self._sandbox
        ref = await routing.current() if routing is not None else None
        if routing is None or ref is None:
            return await asyncio.to_thread(fn, self.direct)
        try:
            # 只有写算沙箱的活动：读（打开会话页列文件）不推迟闲置回收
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
