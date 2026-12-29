from __future__ import annotations

import asyncio
from collections.abc import Iterator
from typing import Any
from uuid import UUID

from atlas_base import Text, said
from sqlalchemy.ext.asyncio import AsyncSession

from ..capacity import CapacityService
from ..db.models import Thread
from ..errors import AppError, Conflict, DependencyUnavailable, NotFound
from ..i18n import t
from ..params import WorkspaceLimits
from ..providers.filesystem import PathEscape, UserFiles, WorkspaceRouting, make_user_files
from ..redisx import shared_redis
from ..repositories.thread import ThreadRepository
from ..sandbox.component import SandboxComponent
from ..sandbox.native import WorkspaceRef
from ..schemas.workspace import (
    WorkspaceDirOut,
    WorkspaceOut,
    WorkspaceRefsOut,
    WorkspaceRefThread,
    WorkspaceSearchOut,
)
from ..settings import Settings

__all__ = ["UploadTooLarge", "WorkspaceInUse", "WorkspaceService"]


class UploadTooLarge(AppError):
    status_code = 413
    code = "UPLOAD_TOO_LARGE"


class WorkspaceInUse(Conflict):
    code = "WORKSPACE_IN_USE"


class WorkspaceService:
    def __init__(
        self, session: AsyncSession, settings: Settings, capacity: CapacityService | None = None
    ) -> None:
        self._session = session
        self._settings = settings
        self._threads = ThreadRepository(session)
        self._capacity = capacity

    async def overview(self, owner: UUID, limits: WorkspaceLimits) -> WorkspaceOut:
        files = make_user_files(self._settings, owner)
        if files is None:
            return WorkspaceOut(configured=False)
        used, count = await asyncio.to_thread(files.usage)
        if self._capacity is not None:
            await self._capacity.record_storage(self._session, owner, used)
        return WorkspaceOut(
            configured=True,
            used_bytes=used,
            files=count,
            quota_bytes=limits.quota,
            upload_max_bytes=limits.upload_max,
        )

    async def list_dir(self, owner: UUID, path: str, *, hidden: bool) -> WorkspaceDirOut:
        files = self._files(owner)
        out = await _call(files.list_dir, path, hidden=hidden)
        return WorkspaceDirOut.model_validate(out)

    async def search(self, owner: UUID, q: str, *, hidden: bool) -> WorkspaceSearchOut:
        files = self._files(owner)
        return WorkspaceSearchOut.model_validate(await _call(files.search, q, hidden=hidden))

    async def files_in(self, owner: UUID, dirs: list[str]) -> list[str]:
        return await _call(self._files(owner).files_in, dirs)

    async def refs(self, owner: UUID, paths: list[str]) -> WorkspaceRefsOut:
        files = self._files(owner)
        rows = await self._threads.using_workspace(owner, _rels(files, paths))
        return WorkspaceRefsOut(
            threads=[
                WorkspaceRefThread(
                    id=t.thread_uuid, title=t.title, workspace_dir=t.workspace_dir, running=running
                )
                for t, running in rows
            ]
        )

    async def open(self, owner: UUID, path: str) -> tuple[Any, int]:
        files = self._files(owner)
        return await _call(files.open, path)

    async def zip(self, owner: UUID, path: str) -> Iterator[bytes]:
        files = self._files(owner)
        rel = await _call(files.rel, path)
        if not await asyncio.to_thread(files.is_dir, rel):
            raise NotFound(t("workspace.noFolder", path=path), path=path)
        return files.zip(rel)

    async def check_upload(self, owner: UUID, size: int, limits: WorkspaceLimits) -> None:
        if limits.upload_max and size > limits.upload_max:
            raise UploadTooLarge(
                t("workspace.fileTooLarge", upload_max=_mb(limits.upload_max)), size=size
            )
        files = make_user_files(self._settings, owner)
        if files is None:
            return
        measured: list[int] = []

        async def measure() -> int:
            if not measured:
                measured.append((await asyncio.to_thread(files.usage))[0])
            return measured[0]

        if limits.quota:
            used = await measure()
            if used + size > limits.quota:
                raise UploadTooLarge(
                    t(
                        "workspace.quotaFull",
                        quota=_mb(limits.quota),
                        used=_mb(used),
                    ),
                    used=used,
                    quota=limits.quota,
                )
        if self._capacity is not None:
            quota_limits = await self._capacity.limits()
            admission = await self._capacity.admit_storage(
                self._session, owner, measure=measure, adding=size, limits=quota_limits
            )
            if not admission.allowed:
                raise UploadTooLarge(
                    t(
                        "workspace.organizationFull",
                        mb=_mb(admission.limit or 0),
                        used=_mb(admission.used),
                    ),
                    used=admission.used,
                    quota=admission.limit,
                )

    async def put(self, owner: UUID, path: str, data: bytes, limits: WorkspaceLimits) -> int:
        await self.check_upload(owner, len(data), limits)
        async with self._routed(owner) as files:
            return await _acall(files.put, path, data)

    async def mkdir(self, owner: UUID, path: str) -> str:
        files = self._files(owner)
        return await _call(files.mkdir, path)

    async def move(self, owner: UUID, src: str, dst: str) -> str:
        files = self._files(owner)
        rel = await _call(files.rel, src)
        if not rel:
            raise AppError(t("workspace.cantMoveRoot"))
        users = await self._threads.using_workspace(owner, [rel])
        is_folder = bool(users) and await asyncio.to_thread(files.is_dir, rel)
        if is_folder:
            names = [_quoted(thread) for thread, _ in users[:3]]
            raise WorkspaceInUse(
                t(
                    "workspace.usedBy",
                    names=names,
                )
                if len(users) <= 3
                else t(
                    "workspace.usedByMany",
                    names=names,
                    count=len(users),
                ),
                threads=[str(thread.thread_uuid) for thread, _ in users],
            )
        return await _call(files.move, src, dst)

    async def delete(self, owner: UUID, paths: list[str]) -> None:
        files = self._files(owner)
        rels = _rels(files, paths)
        if "" in rels:
            raise AppError(t("workspace.cantDeleteRoot"))
        _, dirs = await _call(files.kinds, rels)
        busy = [
            thread
            for thread, running in await self._threads.using_workspace(owner, dirs)
            if running
        ]
        if busy:
            names = [_quoted(thread) for thread in busy[:3]]
            raise WorkspaceInUse(
                t("workspace.inUse", names=names),
                threads=[str(thread.thread_uuid) for thread in busy],
            )
        async with self._routed(owner) as routed:
            await _acall(routed.delete, paths)

    def _files(self, owner: UUID) -> UserFiles:
        files = make_user_files(self._settings, owner)
        if files is None:
            raise NotFound(t("workspace.noStorage"))
        return files

    def _routed(self, owner: UUID) -> _Routed:
        return _Routed(self._settings, owner)


class _Routed:
    def __init__(self, settings: Settings, owner: UUID) -> None:
        self._settings = settings
        self._owner = owner
        self._redis: Any = None

    async def __aenter__(self) -> UserFiles:
        routing = None
        if self._settings.sandbox_enabled:
            sandbox = SandboxComponent.build(self._settings, shared_redis())
            routing = WorkspaceRouting(
                sandbox.native, sandbox.exec, WorkspaceRef(self._owner, self._owner)
            )
        files = make_user_files(self._settings, self._owner, routing=routing)
        if files is None:
            raise NotFound(t("workspace.noStorage"))
        return files

    async def __aexit__(self, *exc: object) -> None:
        return None


def _quoted(thread: Thread) -> Text:
    return t("workspace.quoted", title=thread.title or t("workspace.untitledChat"))


def _rels(files: UserFiles, paths: list[str]) -> list[str]:
    try:
        return [files.rel(p) for p in paths]
    except PathEscape as exc:
        raise _translate(exc, (paths,)) from exc


async def _call(fn: Any, *args: Any, **kwargs: Any) -> Any:
    try:
        return await asyncio.to_thread(fn, *args, **kwargs)
    except Exception as exc:
        raise _translate(exc, args) from exc


async def _acall(fn: Any, *args: Any) -> Any:
    try:
        return await fn(*args)
    except Exception as exc:
        raise _translate(exc, args) from exc


def _translate(exc: Exception, args: tuple[Any, ...]) -> Exception:
    first = args[0] if args else ""
    path = ", ".join(first[:3]) if isinstance(first, list) else str(first)
    if isinstance(exc, AppError):
        return exc
    if isinstance(exc, PathEscape):
        return AppError(said(exc), path=path)
    if isinstance(exc, FileExistsError):
        return Conflict(said(exc), path=path)
    if isinstance(exc, FileNotFoundError):
        return NotFound(t("workspace.noPath", path=path), path=path)
    if isinstance(exc, OSError):
        return DependencyUnavailable(said(exc), path=path)
    return exc


def _mb(n: int) -> str:
    return f"{n / 1024 / 1024:.0f} MB" if n < 1024**3 else f"{n / 1024**3:.1f} GB"
