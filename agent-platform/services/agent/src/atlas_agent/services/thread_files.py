from __future__ import annotations

import asyncio
import base64
import binascii
import logging
from typing import TYPE_CHECKING, Any
from uuid import UUID

from atlas_base import said
from atlas_engine.contracts import SandboxUnavailable
from sqlalchemy.ext.asyncio import AsyncSession

from ..db.models import Thread
from ..errors import BadRequest, Conflict, DependencyUnavailable, Forbidden, NotFound
from ..i18n import t
from ..providers.filesystem import PathEscape, WorkspaceListing, WorkspaceRouting, make_workspace
from ..redisx import shared_redis
from ..repositories.thread import ThreadRepository
from ..sandbox.component import SandboxComponent
from ..sandbox.exec import PollingPolicy, SandboxNotRunning, SandboxProfileDenied, exec_in_running
from ..sandbox.native import WorkspaceRef
from ..schemas.thread import SandboxExecIn, SandboxExecOut, WorkspaceFilesOut
from ..settings import Settings

if TYPE_CHECKING:
    from atlas_redis import RedisClient

__all__ = ["SandboxNotRunningError", "ThreadFiles"]

logger = logging.getLogger(__name__)

SANDBOX_EXEC_FILES_MAX = 10 * 1024 * 1024


class SandboxNotRunningError(Conflict):
    code = "SANDBOX_NOT_RUNNING"


class ThreadFiles:
    def __init__(self, session: AsyncSession, settings: Settings) -> None:
        self._threads = ThreadRepository(session)
        self._settings = settings

    async def open(self, thread_id: UUID, path: str) -> tuple[Any, int]:
        listing = await self._listing(thread_id)
        if listing is None:
            raise NotFound(t("workspace.noStorage"))
        try:
            return await asyncio.to_thread(listing.open, path)
        except PathEscape as exc:
            raise BadRequest(said(exc), path=path) from exc
        except FileNotFoundError as exc:
            raise NotFound(t("sandbox.noFile", path=path), path=path) from exc

    async def put(self, thread_id: UUID, path: str, data: bytes) -> int:
        redis = shared_redis() if self._settings.sandbox_enabled else None
        listing = await self._listing(thread_id, redis=redis)
        if listing is None:
            raise NotFound(t("workspace.noStorage"))
        try:
            return await listing.put(path, data)
        except PathEscape as exc:
            raise BadRequest(said(exc), path=path) from exc
        except OSError as exc:
            raise DependencyUnavailable(said(exc), thread_id=str(thread_id)) from exc

    async def exec(self, thread_id: UUID, payload: SandboxExecIn) -> SandboxExecOut:
        thread = await self._thread(thread_id)
        if not self._settings.sandbox_enabled:
            raise SandboxNotRunningError(t("sandbox.off"))
        files: list[tuple[str, bytes]] = []
        for f in payload.files:
            try:
                files.append((f.path, base64.b64decode(f.content_b64, validate=True)))
            except binascii.Error as exc:
                raise BadRequest(t("sandbox.badBase64"), path=f.path) from exc
        if sum(len(data) for _, data in files) > SANDBOX_EXEC_FILES_MAX:
            raise BadRequest(
                t(
                    "sandbox.filesTooLarge",
                    sandbox_exec_files_max=SANDBOX_EXEC_FILES_MAX // 1024 // 1024,
                )
            )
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
            raise SandboxNotRunningError(said(exc), thread_id=str(thread_id)) from exc
        except SandboxProfileDenied as exc:
            raise Forbidden(said(exc), thread_id=str(thread_id)) from exc
        except SandboxUnavailable as exc:
            raise DependencyUnavailable(said(exc), thread_id=str(thread_id)) from exc
        return SandboxExecOut(
            exit_code=result.exit_code, output=result.output, truncated=result.truncated
        )

    async def _listing(
        self, thread_id: UUID, *, redis: RedisClient | None = None
    ) -> WorkspaceListing | None:
        thread = await self._thread(thread_id)
        fs = make_workspace(
            self._settings,
            thread.owner_uuid,
            thread.thread_uuid,
            thread.workspace_dir,
            routing=self._routing(thread, redis) if redis is not None else None,
            space=thread.space_prefix,
        )
        return None if fs is None else WorkspaceListing(fs)

    def _routing(self, thread: Thread, redis: RedisClient) -> WorkspaceRouting:
        sandbox = SandboxComponent.build(self._settings, redis)
        return WorkspaceRouting(sandbox.native, sandbox.exec, WorkspaceRef.of_thread(thread))

    async def _thread(self, thread_id: UUID) -> Thread:
        found = await self._threads.get(thread_id)
        if found is None:
            raise NotFound(t("chat.missingId", thread_id=thread_id), thread_id=str(thread_id))
        return found[0]

    async def list(self, thread_id: UUID) -> WorkspaceFilesOut:
        listing = await self._listing(thread_id)
        if listing is None:
            return WorkspaceFilesOut(configured=False, data=[])
        files, truncated = await asyncio.to_thread(listing.list)
        return WorkspaceFilesOut(configured=True, data=files, truncated=truncated)  # type: ignore[arg-type]
