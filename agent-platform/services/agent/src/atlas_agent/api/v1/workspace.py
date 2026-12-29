from __future__ import annotations

from typing import Annotated
from urllib.parse import quote

from atlas_base import localize
from fastapi import APIRouter, Query, Request, Response, status
from fastapi.responses import StreamingResponse
from starlette.concurrency import iterate_in_threadpool

from ...auth.authz import PrincipalDep
from ...capacity import CapacityService
from ...deps import RedisDep, SessionDep, SettingsDep
from ...i18n import t
from ...params import WorkspaceLimits
from ...schemas.thread import PreviewSessionOut
from ...schemas.workspace import (
    WorkspaceDirOut,
    WorkspaceDirsIn,
    WorkspaceFilePathsOut,
    WorkspaceFolderIn,
    WorkspaceMoveIn,
    WorkspaceOut,
    WorkspacePathOut,
    WorkspacePathsIn,
    WorkspaceRefsOut,
    WorkspaceSearchOut,
)
from ...services.preview import PreviewTokens
from ...services.workspace import UploadTooLarge, WorkspaceService

router = APIRouter(prefix="/workspace", tags=["workspace"])

PathQ = Annotated[str, Query(max_length=1024)]


async def workspace_limits(request: Request) -> WorkspaceLimits:
    return await request.app.state.runtime_config.workspace_limits()


def capacity(request: Request) -> CapacityService | None:
    return getattr(request.app.state, "capacity", None)


async def read_upload(request: Request, limit: int) -> bytes:
    declared = request.headers.get("content-length", "")
    if limit and declared.isdigit() and int(declared) > limit:
        raise UploadTooLarge(t("workspace.fileTooLargeMb", limit=limit // 1024 // 1024))
    buf = bytearray()
    async for chunk in request.stream():
        buf += chunk
        if limit and len(buf) > limit:
            raise UploadTooLarge(t("workspace.fileTooLargeMb", limit=limit // 1024 // 1024))
    return bytes(buf)


@router.get("", response_model=WorkspaceOut)
async def overview(
    request: Request, session: SessionDep, settings: SettingsDep, principal: PrincipalDep
) -> WorkspaceOut:
    """占用、配额、单个文件上传上限。"""
    limits = await workspace_limits(request)
    service = WorkspaceService(session, settings, capacity(request))
    return await service.overview(principal.uid, limits)


@router.get("/entries", response_model=WorkspaceDirOut)
async def list_entries(
    session: SessionDep,
    settings: SettingsDep,
    principal: PrincipalDep,
    dir: PathQ = "",
    hidden: bool = False,
) -> WorkspaceDirOut:
    """列一层：文件夹（文件数、大小）和文件。hidden = 也列点开头的（会话的内部记录 .atlas）。"""
    return await WorkspaceService(session, settings).list_dir(principal.uid, dir, hidden=hidden)


@router.get("/search", response_model=WorkspaceSearchOut)
async def search(
    session: SessionDep,
    settings: SettingsDep,
    principal: PrincipalDep,
    q: Annotated[str, Query(min_length=1, max_length=200)],
    hidden: bool = False,
) -> WorkspaceSearchOut:
    """按名称找文件和文件夹（不搜内容）。"""
    return await WorkspaceService(session, settings).search(principal.uid, q, hidden=hidden)


@router.post("/files/in", response_model=WorkspaceFilePathsOut)
async def files_in(
    payload: WorkspaceDirsIn, session: SessionDep, settings: SettingsDep, principal: PrincipalDep
) -> WorkspaceFilePathsOut:
    """这些目录里直接有哪些文件（不含下级目录里的）：上传前判断同名。不存在的目录当成空的。"""
    paths = await WorkspaceService(session, settings).files_in(principal.uid, payload.dirs)
    return WorkspaceFilePathsOut(paths=paths)


@router.post("/refs", response_model=WorkspaceRefsOut)
async def refs(
    payload: WorkspacePathsIn, session: SessionDep, settings: SettingsDep, principal: PrincipalDep
) -> WorkspaceRefsOut:
    """把这些目录（或它们下面的目录）当工作目录的会话：改名、删除前给用户看。"""
    return await WorkspaceService(session, settings).refs(principal.uid, payload.paths)


@router.put("/files", status_code=status.HTTP_201_CREATED, response_model=WorkspacePathOut)
async def upload(
    request: Request,
    session: SessionDep,
    settings: SettingsDep,
    principal: PrincipalDep,
    path: Annotated[str, Query(min_length=1, max_length=1024)],
) -> WorkspacePathOut:
    """把请求体原样写成一个文件（覆盖同名；父目录不存在就一并出现）。"""
    limits = await workspace_limits(request)
    data = await read_upload(request, limits.upload_max)
    service = WorkspaceService(session, settings, capacity(request))
    size = await service.put(principal.uid, path, data, limits)
    return WorkspacePathOut(path=path.strip("/"), size=size)


@router.get("/files/download", response_class=StreamingResponse)
async def download(
    session: SessionDep,
    settings: SettingsDep,
    principal: PrincipalDep,
    path: Annotated[str, Query(min_length=1, max_length=1024)],
) -> StreamingResponse:
    body, size = await WorkspaceService(session, settings).open(principal.uid, path)
    name = path.rstrip("/").rsplit("/", 1)[-1] or "file"
    return StreamingResponse(
        iterate_in_threadpool(body.iter_chunks(64 * 1024)),
        media_type="application/octet-stream",
        headers={
            "Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}",
            "Content-Length": str(size),
        },
    )


@router.get("/zip", response_class=StreamingResponse)
async def download_zip(
    session: SessionDep, settings: SettingsDep, principal: PrincipalDep, path: PathQ = ""
) -> StreamingResponse:
    """把一个文件夹打包成 zip 下载（流式，不含隐藏文件）。path 为空 = 整个工作空间。"""
    chunks = await WorkspaceService(session, settings).zip(principal.uid, path)
    name = (path.strip("/").rsplit("/", 1)[-1] or localize(t("workspace.name"))) + ".zip"
    return StreamingResponse(
        iterate_in_threadpool(chunks),
        media_type="application/zip",
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}"},
    )


@router.post("/folders", status_code=status.HTTP_201_CREATED, response_model=WorkspacePathOut)
async def make_folder(
    payload: WorkspaceFolderIn, session: SessionDep, settings: SettingsDep, principal: PrincipalDep
) -> WorkspacePathOut:
    path = await WorkspaceService(session, settings).mkdir(principal.uid, payload.path)
    return WorkspacePathOut(path=path)


@router.post("/move", response_model=WorkspacePathOut)
async def move(
    payload: WorkspaceMoveIn, session: SessionDep, settings: SettingsDep, principal: PrincipalDep
) -> WorkspacePathOut:
    """改名 / 移动一个文件或文件夹。有会话以它为工作目录的文件夹不能动（409）。"""
    path = await WorkspaceService(session, settings).move(principal.uid, payload.src, payload.dst)
    return WorkspacePathOut(path=path)


@router.post("/delete", status_code=status.HTTP_204_NO_CONTENT)
async def delete(
    payload: WorkspacePathsIn, session: SessionDep, settings: SettingsDep, principal: PrincipalDep
) -> Response:
    """删一批文件、文件夹（不可恢复）。其中有正在运行的会话的工作目录就一个都不删（409）。"""
    await WorkspaceService(session, settings).delete(principal.uid, payload.paths)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/preview", response_model=PreviewSessionOut)
async def create_preview(
    request: Request, redis: RedisDep, settings: SettingsDep, principal: PrincipalDep
) -> PreviewSessionOut:
    """签发预览令牌，根是这个人的全部文件。站点在 GET /v1/previews/{token}/… 下。"""
    service = PreviewTokens(redis, settings)
    token, expires_at = await service.issue_files(principal.uid)
    return PreviewSessionOut(
        base_url=service.base_url(token, request_base=str(request.base_url)),
        expires_at=expires_at,
    )
