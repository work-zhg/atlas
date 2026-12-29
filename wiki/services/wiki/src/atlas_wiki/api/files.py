from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from typing import Annotated, TypedDict
from urllib.parse import quote

from fastapi import APIRouter, Query
from fastapi.responses import StreamingResponse

from ..content import FileKind, StoredFile, Tree, kind_of, media_type
from ..preview import PreviewState, View
from .deps import CommitQ, OpenedDep, PathQ, Target, WikiDep, entry_of
from .projects import EditOut, ProjectOut, edit_view, project_view

__all__ = ["router"]

router = APIRouter(prefix="/v1/projects/{project_id}", tags=["文件"])

_LOCKED = {
    "X-Content-Type-Options": "nosniff",
    "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; sandbox",
    "Cache-Control": "private, max-age=300",
}


class FileOut(TypedDict):
    path: str
    kind: FileKind
    size: int
    blob_id: str


class TreeOut(TypedDict):
    project: ProjectOut
    commit: str | None
    at: datetime
    stale: bool
    home: str | None
    files: list[FileOut]
    edit: EditOut


class SheetOut(TypedDict):
    name: str
    rows: Sequence[Sequence[str]]
    truncated: bool


class PreviewOut(TypedDict):
    path: str
    kind: FileKind
    size: int
    blob_id: str
    commit: str
    state: PreviewState
    view: View
    text: str | None
    sheets: list[SheetOut] | None
    truncated: bool
    reason: str | None


class TextOut(TypedDict):
    path: str
    kind: FileKind
    commit: str
    blob_id: str
    text: str
    offset: int
    total: int


async def _tree(target: Target, commit: str | None) -> Tree:
    if commit is None:
        _, tree = await target.projects.tree(target.project)
        return tree
    return await target.projects.tree_at(target.project, commit)


def _stream(found: StoredFile, name: str, media: str, *, attach: bool) -> StreamingResponse:
    how = "attachment" if attach else "inline"
    return StreamingResponse(
        found.chunks,
        media_type=media,
        headers={
            **_LOCKED,
            "Content-Length": str(found.size),
            "Content-Disposition": f"{how}; filename*=UTF-8''{quote(name, safe='')}",
        },
    )


@router.get("/tree")
async def tree(target: OpenedDep) -> TreeOut:
    """最新的目录，和本人能不能改。Git 连不上时 stale 为真，给上次读到的，at 是当时的时间。"""
    head, found = await target.projects.tree(target.project)
    decision = await target.projects.decision(target.caller, target.project, stale=head.stale)
    home = found.home()
    return {
        "project": project_view(target.project, target.caller, target.level),
        "commit": head.commit_id,
        "at": head.at,
        "stale": head.stale,
        "home": home.path if home is not None else None,
        "files": [
            {"path": e.path, "kind": kind_of(e.path), "size": e.size, "blob_id": e.blob_id}
            for e in found.ordered()
        ],
        "edit": edit_view(decision),
    }


@router.get("/preview")
async def preview(
    target: OpenedDep, wiki: WikiDep, path: PathQ, commit: CommitQ = None
) -> PreviewOut:
    """一个文件怎么看。state 为 running 时正在生成，过一会儿再取。

    view 为 pdf：Word、PPT 取 converted，PDF 取 raw。为 none 的不能预览，只能下载。
    """
    found = await _tree(target, commit)
    entry = entry_of(found, path)
    shown = await wiki.preview.preview(target.id, found.commit_id, entry)
    return {
        "path": path,
        "kind": kind_of(path),
        "size": entry.size,
        "blob_id": entry.blob_id,
        "commit": found.commit_id,
        "state": shown.state,
        "view": shown.view,
        "text": shown.text,
        "sheets": None
        if shown.sheets is None
        else [{"name": s.name, "rows": s.rows, "truncated": s.truncated} for s in shown.sheets],
        "truncated": shown.truncated,
        "reason": shown.reason,
    }


@router.get("/raw", response_class=StreamingResponse)
async def raw(
    target: OpenedDep,
    wiki: WikiDep,
    path: PathQ,
    commit: CommitQ = None,
    download: bool = False,
) -> StreamingResponse:
    """原文件。只有 PDF 和图片能在页面里显示，其他的一律作为附件。"""
    found = await _tree(target, commit)
    entry = entry_of(found, path)
    media = media_type(path)
    content = await wiki.content.open(target.id, found.commit_id, entry)
    return _stream(
        content,
        path.rsplit("/", 1)[-1],
        media or "application/octet-stream",
        attach=download or media is None,
    )


@router.get("/converted", response_class=StreamingResponse)
async def converted(
    target: OpenedDep, wiki: WikiDep, path: PathQ, commit: CommitQ = None
) -> StreamingResponse:
    """Word、PPT 转好的 PDF。先取 preview，state 为 ready 才有。"""
    entry = entry_of(await _tree(target, commit), path)
    name = f"{path.rsplit('/', 1)[-1]}.pdf"
    return _stream(await wiki.preview.converted(entry), name, "application/pdf", attach=False)


@router.get("/text")
async def text(
    target: OpenedDep,
    wiki: WikiDep,
    path: PathQ,
    commit: CommitQ = None,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100_000)] = 20_000,
) -> TextOut:
    """一个文件的文字，给智能体读：Word、Excel、PPT、PDF 是提取出来的。长的分段取。"""
    found = await _tree(target, commit)
    entry = entry_of(found, path)
    whole = await wiki.content.text(target.id, found.commit_id, entry)
    return {
        "path": path,
        "kind": kind_of(path),
        "commit": found.commit_id,
        "blob_id": entry.blob_id,
        "text": whole[offset : offset + limit],
        "offset": offset,
        "total": len(whole),
    }
