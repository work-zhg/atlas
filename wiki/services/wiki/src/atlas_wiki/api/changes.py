from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from typing import Annotated, TypedDict

from fastapi import APIRouter, Path, Query, Request, Response
from pydantic import BaseModel, Field

from ..changes import Done, FileDiff, HistoryEntry, PartOp, RowOp, StagedUse, Way
from ..content import FileKind
from ..repo import ChangeKind
from .deps import CallerDep, EditableDep, OpenedDep, SessionDep, WikiDep

__all__ = ["router"]

router = APIRouter(prefix="/v1", tags=["修改与记录"])

type Text = Annotated[str, Field(min_length=1, max_length=1000)]
CommitId = Annotated[str, Path(pattern=r"^[0-9a-f]{7,64}$")]


class StagedOut(TypedDict):
    id: str
    name: str
    size: int


class DiscardIn(BaseModel):
    ids: list[Text] = Field(min_length=1, max_length=50)


class UploadedIn(BaseModel):
    id: Text
    name: Text
    expected: str | None = Field(default=None, max_length=64)


class UploadIn(BaseModel):
    folder: str = Field(default="", max_length=1000)
    files: list[UploadedIn] = Field(min_length=1, max_length=50)


class ReplaceIn(BaseModel):
    path: Text
    file: UploadedIn


class RenameIn(BaseModel):
    path: Text
    expected: Text
    name: Text


class DeleteIn(BaseModel):
    path: Text
    expected: Text


class DoneOut(TypedDict):
    commit: str
    path: str | None
    updated_links: Sequence[str]


class HistoryOut(TypedDict):
    commit: str
    author: str
    at: datetime
    title: str
    edited_by: str | None
    source: str | None
    local: bool
    reverts: str | None


class HistoryPageOut(TypedDict):
    items: list[HistoryOut]
    next: str | None


class LineOut(TypedDict):
    op: PartOp
    text: str
    marks: Sequence[tuple[int, int]]


class HunkOut(TypedDict):
    label: str | None
    old_start: int
    new_start: int
    lines: list[LineOut]


class CellOut(TypedDict):
    sheet: str
    cell: str
    old: str
    new: str


class RowOut(TypedDict):
    sheet: str
    op: RowOp
    row: int
    values: Sequence[str]


class FileDiffOut(TypedDict):
    path: str
    old_path: str | None
    kind: FileKind
    change: ChangeKind
    way: Way
    old_size: int | None
    new_size: int | None
    added: int
    removed: int
    hunks: list[HunkOut]
    cells: list[CellOut]
    rows: list[RowOut]
    truncated: bool
    format_only: bool


class DiffOut(TypedDict):
    commit: HistoryOut
    parent: str | None
    files: list[FileDiffOut]
    total: int


class StandingOut(TypedDict):
    undone_by: str | None


def _done(done: Done) -> DoneOut:
    return {"commit": done.commit_id, "path": done.path, "updated_links": done.updated_links}


def _entry(e: HistoryEntry) -> HistoryOut:
    return {
        "commit": e.commit_id,
        "author": e.author,
        "at": e.at,
        "title": e.title,
        "edited_by": e.edited_by,
        "source": e.source,
        "local": e.local,
        "reverts": e.reverts,
    }


def _file(d: FileDiff) -> FileDiffOut:
    return {
        "path": d.path,
        "old_path": d.old_path,
        "kind": d.kind,
        "change": d.change,
        "way": d.way,
        "old_size": d.old_size,
        "new_size": d.new_size,
        "added": d.added,
        "removed": d.removed,
        "hunks": [
            {
                "label": h.label,
                "old_start": h.old_start,
                "new_start": h.new_start,
                "lines": [{"op": x.op, "text": x.text, "marks": x.marks} for x in h.lines],
            }
            for h in d.hunks
        ],
        "cells": [{"sheet": c.sheet, "cell": c.cell, "old": c.old, "new": c.new} for c in d.cells],
        "rows": [{"sheet": r.sheet, "op": r.op, "row": r.row, "values": r.values} for r in d.rows],
        "truncated": d.truncated,
        "format_only": d.format_only,
    }


@router.put("/uploads", status_code=201)
async def stage(
    request: Request,
    c: CallerDep,
    wiki: WikiDep,
    session: SessionDep,
    name: Annotated[str, Query(min_length=1, max_length=200)],
) -> StagedOut:
    """把请求体原样存成一个临时文件，还没进项目；用返回的 id 提交。一天没用就删掉。"""
    staged = await wiki.changes(session).stage(c, name, request.stream())
    return {"id": staged.id, "name": staged.name, "size": staged.size}


@router.post("/uploads/discard", status_code=204)
async def discard(body: DiscardIn, c: CallerDep, wiki: WikiDep, session: SessionDep) -> Response:
    await wiki.changes(session).unstage(c, body.ids)
    return Response(status_code=204)


@router.post("/projects/{project_id}/files/upload")
async def upload(
    target: EditableDep, body: UploadIn, wiki: WikiDep, session: SessionDep
) -> DoneOut:
    """几个文件算一次提交。同名的作为新版本，expected 写它现在的 blob_id；新文件不写。"""
    files = [StagedUse(f.id, f.name, f.expected) for f in body.files]
    return _done(
        await wiki.changes(session).upload(target.caller, target.project, body.folder, files)
    )


@router.post("/projects/{project_id}/files/replace")
async def replace(
    target: EditableDep, body: ReplaceIn, wiki: WikiDep, session: SessionDep
) -> DoneOut:
    """上传新版本：名称不变，扩展名要一致。"""
    file = StagedUse(body.file.id, body.file.name, body.file.expected)
    return _done(
        await wiki.changes(session).replace(target.caller, target.project, body.path, file)
    )


@router.post("/projects/{project_id}/files/rename")
async def rename(
    target: EditableDep, body: RenameIn, wiki: WikiDep, session: SessionDep
) -> DoneOut:
    """只改文件名，不换文件夹；其他 Markdown 里指向它的链接一起改。"""
    changes = wiki.changes(session)
    return _done(
        await changes.rename(target.caller, target.project, body.path, body.expected, body.name)
    )


@router.post("/projects/{project_id}/files/delete")
async def delete(
    target: EditableDep, body: DeleteIn, wiki: WikiDep, session: SessionDep
) -> DoneOut:
    """其他 Markdown 里指向它的链接去掉，文字保留。"""
    changes = wiki.changes(session)
    return _done(await changes.delete(target.caller, target.project, body.path, body.expected))


@router.get("/projects/{project_id}/history")
async def history(
    target: OpenedDep,
    wiki: WikiDep,
    session: SessionDep,
    path: Annotated[str | None, Query(max_length=1000)] = None,
    cursor: Annotated[str | None, Query(max_length=4000)] = None,
) -> HistoryPageOut:
    """整个项目或一个文件的修改记录，新的在前；改过名的接着给改名以前的。next 交回来取下一页。"""
    head = None if cursor is not None else await target.projects.head(target.project)
    page = await wiki.changes(session).history(
        target.id, head.commit_id if head is not None else None, path, cursor
    )
    return {"items": [_entry(e) for e in page.items], "next": page.next}


@router.get("/projects/{project_id}/commits/{commit}/diff")
async def diff(target: OpenedDep, commit: CommitId, wiki: WikiDep, session: SessionDep) -> DiffOut:
    """一次修改改了什么：文字按行，CSV、Excel 按单元格，Word 按段落，PPT 按页，其他只给大小。

    CSV、Excel 先把两边的行对上：对得上的给改过的单元格（cell 是改以后的位置），对不上的在 rows 里，
    是新增或删除的整行。parent 是修改之前的那次提交，看删除的文件用它。
    """
    found = await wiki.changes(session).diff(target.id, commit)
    return {
        "commit": _entry(found.entry),
        "parent": found.parent,
        "files": [_file(f) for f in found.files],
        "total": found.total,
    }


@router.get("/projects/{project_id}/commits/{commit}/standing")
async def standing(
    target: OpenedDep, commit: CommitId, wiki: WikiDep, session: SessionDep
) -> StandingOut:
    """这次修改现在是不是已撤销。undone_by 是撤销它的那次提交，要恢复就撤销那一次。"""
    head = await target.projects.head(target.project)
    if head.commit_id is None:
        return {"undone_by": None}
    now = await wiki.changes(session).standing(target.id, head.commit_id, commit)
    return {"undone_by": now.undone_by}


@router.post("/projects/{project_id}/commits/{commit}/revert")
async def revert(
    target: EditableDep, commit: CommitId, wiki: WikiDep, session: SessionDep
) -> DoneOut:
    """撤销一次修改：再提交一次，内容反过来；撤销一次「撤销」就是恢复。

    之后又改过同样内容的，回 409 REVERT_BLOCKED，details.blocked_by 是要先撤销的那几次。
    """
    return _done(await wiki.changes(session).revert(target.caller, target.project, commit))
