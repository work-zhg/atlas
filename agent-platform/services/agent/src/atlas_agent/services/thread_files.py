"""ThreadFiles：会话工作区的界面入口（c4-model/agent/conversation/code-conversation-workspace-context.html）。

列、打开、上传工作目录里的文件；评测在正在运行的沙箱里原地校验。本机 CLI 会话的文件在用户电脑上，
归设备组件（device/files.py），不经这里。
"""

from __future__ import annotations

import asyncio
import base64
import binascii
import logging
from typing import TYPE_CHECKING, Any
from uuid import UUID

from atlas_engine.contracts import SandboxUnavailable
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import Settings
from ..db.models import Thread
from ..errors import BadRequest, Conflict, DependencyUnavailable, Forbidden, NotFound
from ..providers.filesystem import PathEscape, WorkspaceListing, WorkspaceRouting, make_workspace
from ..redisx import shared_redis
from ..repositories.thread import ThreadRepository
from ..sandbox.component import SandboxComponent
from ..sandbox.exec import PollingPolicy, SandboxNotRunning, SandboxProfileDenied, exec_in_running
from ..sandbox.native import WorkspaceRef
from ..schemas.thread import SandboxExecIn, SandboxExecOut, WorkspaceFilesOut

if TYPE_CHECKING:
    import redis.asyncio as aioredis

__all__ = ["SandboxNotRunningError", "ThreadFiles"]

logger = logging.getLogger(__name__)

#: 直接执行时随命令写进沙箱的文件合计上限（与工作区上传一致）
SANDBOX_EXEC_FILES_MAX = 10 * 1024 * 1024


class SandboxNotRunningError(Conflict):
    kind = "sandbox_not_running"


class ThreadFiles:
    def __init__(self, session: AsyncSession, settings: Settings) -> None:
        self._threads = ThreadRepository(session)
        self._settings = settings

    async def open(self, thread_id: UUID, path: str) -> tuple[Any, int]:
        listing = await self._listing(thread_id)
        if listing is None:
            raise NotFound("没有配置对象存储，这个部署没有文件能力")
        try:
            return await asyncio.to_thread(listing.open, path)
        except PathEscape as exc:
            raise BadRequest(str(exc), path=path) from exc
        except Exception as exc:  # NoSuchKey 等
            raise NotFound(f"工作区里没有文件 {path}", path=path) from exc

    async def put(self, thread_id: UUID, path: str, data: bytes) -> int:
        """用户上传：和模型的写走同一个选路 —— 沙箱在跑时经沙箱写，只有一个写入方。"""
        redis = shared_redis() if self._settings.sandbox_enabled else None
        listing = await self._listing(thread_id, redis=redis)
        if listing is None:
            raise NotFound("没有配置对象存储，这个部署没有文件能力")
        try:
            return await listing.put(path, data)
        except PathEscape as exc:
            raise BadRequest(str(exc), path=path) from exc
        except OSError as exc:  # 沙箱在跑却不响应：不悄悄改写对象存储
            raise DependencyUnavailable(str(exc), thread_id=str(thread_id)) from exc

    async def exec(self, thread_id: UUID, payload: SandboxExecIn) -> SandboxExecOut:
        """在会话正在运行的**评测档**沙箱里执行一条命令，等它结束（评测原地校验）。

        不新建沙箱、只认评测档：见 sandbox/exec 的 exec_in_running。
        """
        thread = await self._thread(thread_id)
        if not self._settings.sandbox_enabled:
            raise SandboxNotRunningError("这个部署没有开启沙箱")
        files: list[tuple[str, bytes]] = []
        for f in payload.files:
            try:
                files.append((f.path, base64.b64decode(f.content_b64, validate=True)))
            except binascii.Error as exc:
                raise BadRequest("content_b64 不是合法的 base64", path=f.path) from exc
        if sum(len(data) for _, data in files) > SANDBOX_EXEC_FILES_MAX:
            raise BadRequest(f"文件合计超过 {SANDBOX_EXEC_FILES_MAX // 1024 // 1024} MB")
        settings = self._settings
        try:
            logger.info("会话 %s 在评测档沙箱里直接执行命令", thread_id)
            sandbox = SandboxComponent.build(settings, shared_redis())
            result = await exec_in_running(
                sandbox.native,
                sandbox.exec,
                sandbox.ledger,
                WorkspaceRef.of_thread(thread),
                command=payload.command,
                profile="bench",
                cwd=payload.cwd,
                timeout=payload.timeout_s,
                files=files,
                output_limit=settings.sandbox_output_limit_bytes,
                polling=PollingPolicy(settings.sandbox_poll_min_s, settings.sandbox_poll_max_s),
            )
        except SandboxNotRunning as exc:
            raise SandboxNotRunningError(str(exc), thread_id=str(thread_id)) from exc
        except SandboxProfileDenied as exc:
            raise Forbidden(str(exc), thread_id=str(thread_id)) from exc
        except SandboxUnavailable as exc:
            # 执行途中沙箱没了 / 连不上：校验没做成，不是校验没通过
            raise DependencyUnavailable(str(exc), thread_id=str(thread_id)) from exc
        return SandboxExecOut(
            exit_code=result.exit_code, output=result.output, truncated=result.truncated
        )

    async def _listing(
        self, thread_id: UUID, *, redis: aioredis.Redis | None = None
    ) -> WorkspaceListing | None:
        """redis：要按沙箱选路时给（上传）；列举、打开直连对象存储，不用给。"""
        thread = await self._thread(thread_id)
        fs = make_workspace(
            self._settings,
            thread.owner_uuid,
            thread.thread_uuid,
            # ★ 子会话的工作目录与根会话相同（建子会话时复制的）
            thread.workspace_dir,
            routing=self._routing(thread, redis) if redis is not None else None,
            space=thread.space_prefix,
        )
        return None if fs is None else WorkspaceListing(fs)

    def _routing(self, thread: Thread, redis: aioredis.Redis) -> WorkspaceRouting:
        sandbox = SandboxComponent.build(self._settings, redis)
        return WorkspaceRouting(sandbox.native, sandbox.exec, WorkspaceRef.of_thread(thread))

    async def _thread(self, thread_id: UUID) -> Thread:
        found = await self._threads.get(thread_id)
        if found is None:
            raise NotFound(f"会话 {thread_id} 不存在", thread_id=str(thread_id))
        return found[0]

    async def list(self, thread_id: UUID) -> WorkspaceFilesOut:
        """列工作区的真实内容，而不是靠 file.written 事件拼 —— acp 子智能体的 CLI
        在 Pod 里直接写挂载的工作区，平台侧没有任何事件。"""
        listing = await self._listing(thread_id)
        if listing is None:
            return WorkspaceFilesOut(configured=False, data=[])
        files, truncated = await asyncio.to_thread(listing.list)
        return WorkspaceFilesOut(configured=True, data=files, truncated=truncated)  # type: ignore[arg-type]
