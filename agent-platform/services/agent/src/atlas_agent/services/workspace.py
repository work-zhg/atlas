from __future__ import annotations

import asyncio
from collections.abc import Iterator
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from ..capacity import CapacityService
from ..errors import AppError, Conflict, DependencyUnavailable, NotFound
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
            raise NotFound(f"工作空间里没有文件夹 {path}", path=path)
        return files.zip(rel)

    async def check_upload(self, owner: UUID, size: int, limits: WorkspaceLimits) -> None:
        if limits.upload_max and size > limits.upload_max:
            raise UploadTooLarge(f"文件超过单个 {_mb(limits.upload_max)} 的上限", size=size)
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
                    f"工作空间存储配额 {_mb(limits.quota)} 已用 {_mb(used)}，放不下这个文件",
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
                    f"本租户的工作空间存储份额 {_mb(admission.limit or 0)} 已用 "
                    f"{_mb(admission.used)}，放不下这个文件",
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
            raise AppError("不能移动工作空间的根目录")
        users = await self._threads.using_workspace(owner, [rel])
        is_folder = bool(users) and await asyncio.to_thread(files.is_dir, rel)
        if is_folder:
            names = "、".join(f"「{t.title or '未命名对话'}」" for t, _ in users[:3])
            more = f" 等 {len(users)} 个" if len(users) > 3 else ""
            raise WorkspaceInUse(
                f"{names}{more}对话以这里为工作目录，工作目录定了不能换，所以不能改名或移动",
                threads=[str(t.thread_uuid) for t, _ in users],
            )
        return await _call(files.move, src, dst)

    async def delete(self, owner: UUID, paths: list[str]) -> None:
        files = self._files(owner)
        rels = _rels(files, paths)
        if "" in rels:
            raise AppError("不能删除工作空间的根目录")
        _, dirs = await _call(files.kinds, rels)
        busy = [t for t, running in await self._threads.using_workspace(owner, dirs) if running]
        if busy:
            names = "、".join(f"「{t.title or '未命名对话'}」" for t in busy[:3])
            raise WorkspaceInUse(
                f"{names}正在运行，它的工作目录在要删除的范围里，等它结束再删",
                threads=[str(t.thread_uuid) for t in busy],
            )
        async with self._routed(owner) as routed:
            await _acall(routed.delete, paths)

    def _files(self, owner: UUID) -> UserFiles:
        files = make_user_files(self._settings, owner)
        if files is None:
            raise NotFound("没有配置对象存储，这个部署没有文件能力")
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
            raise NotFound("没有配置对象存储，这个部署没有文件能力")
        return files

    async def __aexit__(self, *exc: object) -> None:
        return None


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
    path = "、".join(first[:3]) if isinstance(first, list) else str(first)
    if isinstance(exc, AppError):
        return exc
    if isinstance(exc, PathEscape):
        return AppError(str(exc), path=path)
    if isinstance(exc, FileExistsError):
        return Conflict(str(exc), path=path)
    if isinstance(exc, FileNotFoundError):
        return NotFound(f"工作空间里没有 {path}", path=path)
    if isinstance(exc, OSError):
        return DependencyUnavailable(str(exc), path=path)
    return exc


def _mb(n: int) -> str:
    return f"{n / 1024 / 1024:.0f} MB" if n < 1024**3 else f"{n / 1024**3:.1f} GB"
