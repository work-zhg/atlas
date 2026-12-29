from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal, TypedDict
from uuid import UUID

from atlas_ucclient import LevelName
from fastapi import APIRouter, Header, Query, Response
from pydantic import BaseModel, Field

from ..access import (
    Caller,
    EditDecision,
    Level,
    ProjectStatus,
    PushRule,
    Visibility,
    decide,
)
from ..conversations import thread_of
from ..projects import Project
from ..repo import RepoRef
from ..search import ProjectFigures
from .deps import CallerDep, EditableDep, OpenedDep, OwnedDep, SessionDep, WikiDep

__all__ = ["router"]

router = APIRouter(prefix="/v1", tags=["项目"])


class MeOut(TypedDict):
    uid: str
    name: str
    can_create: bool
    max_file_bytes: int


class RepoIn(BaseModel):
    instance_id: UUID
    remote_id: str = Field(min_length=1, max_length=64)

    @property
    def ref(self) -> RepoRef:
        return RepoRef(self.instance_id, self.remote_id)


class ProjectIn(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    description: str = Field(default="", max_length=500)
    visibility: Visibility = Visibility.PUBLIC
    repo: RepoIn | None = None


class ProjectPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=60)
    description: str | None = Field(default=None, max_length=500)
    visibility: Visibility | None = None


class ArchiveIn(BaseModel):
    archived: bool


class ProjectOut(TypedDict):
    id: UUID
    name: str
    description: str
    visibility: Visibility
    status: ProjectStatus
    error: str | None
    archived: bool
    push_rule: PushRule
    level: LevelName
    editable: bool
    created_by_me: bool
    adopted: bool
    removable: bool
    files: int
    changed_at: datetime


class ProjectsOut(TypedDict):
    items: list[ProjectOut]
    total: int


class CountsOut(TypedDict):
    all: int
    mine: int
    archived: int


class CheckoutOut(TypedDict):
    project_id: UUID
    name: str
    level: LevelName
    clone_url: str
    ssh_url: str
    branch: str


class SignatureOut(TypedDict):
    author_name: str
    author_email: str
    edited_by: str | None


class PreparedOut(CheckoutOut):
    signature: SignatureOut


class EditOut(TypedDict):
    allowed: bool
    reason: str | None
    message: str | None


def project_view(
    p: Project, caller: Caller, level: Level, figures: ProjectFigures | None = None
) -> ProjectOut:
    return {
        "id": p.project_uuid,
        "name": p.name,
        "description": p.description,
        "visibility": Visibility(p.visibility),
        "status": ProjectStatus(p.status),
        "error": p.problem,
        "archived": p.archived_at is not None,
        "push_rule": PushRule(p.push_rule),
        "level": level.code,
        "editable": decide(p, level).allowed,
        "created_by_me": str(p.created_by) == caller.auth_uid,
        "adopted": p.adopted,
        "removable": p.removable,
        "files": figures.files if figures is not None else 0,
        "changed_at": figures.changed_at if figures is not None else p.created_at,
    }


def edit_view(decision: EditDecision) -> EditOut:
    reason = decision.reason
    return {
        "allowed": decision.allowed,
        "reason": reason.value if reason is not None else None,
        "message": reason.text if reason is not None else None,
    }


@router.get("/me")
async def me(c: CallerDep, wiki: WikiDep) -> MeOut:
    limits = await wiki.limits.load()
    return {
        "uid": c.auth_uid,
        "name": c.name,
        "can_create": wiki.access.can_create(c),
        "max_file_bytes": limits.file_bytes,
    }


@router.get("/projects")
async def list_projects(
    c: CallerDep,
    wiki: WikiDep,
    session: SessionDep,
    scope: Literal["all", "mine", "archived"] = "all",
    q: Annotated[str, Query(max_length=100)] = "",
    ids: Annotated[list[UUID] | None, Query(max_length=100)] = None,
    agent_uid: Annotated[str | None, Query(max_length=64)] = None,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
) -> ProjectsOut:
    """能看到的项目。mine 只列单独授过权的和自己新建的；archived 只列自己是 Owner 的。

    写了 ids 就只取这几个。agent_uid 是数字员工时，只列本人和它都看得到的，level、editable
    也按两边都有的算。editable 按 30 秒内的权限判断，真正修改之前再用 checkout 确认。
    """
    visible = await wiki.access.visible(c, agent_uid=agent_uid)
    rows, total = await wiki.projects(session).repo.page(
        visible,
        c.creator(agent_uid),
        q=q,
        only=ids,
        archived=scope == "archived",
        mine=scope == "mine",
        offset=offset,
        limit=limit,
    )
    figures = await wiki.search(session).figures([p.project_uuid for p in rows])
    return {
        "items": [
            project_view(p, c, visible.level(p.project_uuid), figures.get(p.project_uuid))
            for p in rows
        ],
        "total": total,
    }


@router.get("/projects/counts")
async def count_projects(c: CallerDep, wiki: WikiDep, session: SessionDep) -> CountsOut:
    visible = await wiki.access.visible(c)
    repo, me = wiki.projects(session).repo, UUID(c.auth_uid)
    return {
        "all": await repo.count(visible, me),
        "mine": await repo.count(visible, me, mine=True),
        "archived": await repo.count(visible, me, archived=True),
    }


@router.post("/projects", status_code=202)
async def create_project(
    body: ProjectIn, c: CallerDep, wiki: WikiDep, session: SessionDep
) -> ProjectOut:
    """马上返回「创建中」，建仓库在后台做；断了会自动接着做。

    给 repo 就不建仓库，用企业已经接入的那一个：仓库里的成员按角色写进授权，文件不动。
    """
    repo = body.repo.ref if body.repo is not None else None
    project = await wiki.projects(session).create(
        c, body.name, body.description, body.visibility, repo
    )
    return project_view(project, c, Level.OWNER)


@router.get("/projects/{project_id}")
async def get_project(
    project_id: UUID, c: CallerDep, wiki: WikiDep, session: SessionDep
) -> ProjectOut:
    project, level = await wiki.projects(session).view(c, project_id)
    figures = await wiki.search(session).figures([project_id])
    return project_view(project, c, level, figures.get(project_id))


@router.post("/projects/{project_id}/retry", status_code=202)
async def retry_project(
    project_id: UUID, c: CallerDep, wiki: WikiDep, session: SessionDep
) -> ProjectOut:
    projects = wiki.projects(session)
    project, level = await projects.view(c, project_id)
    await projects.retry(project)
    return project_view(project, c, level)


@router.patch("/projects/{project_id}")
async def update_project(target: OwnedDep, body: ProjectPatch) -> ProjectOut:
    await target.projects.update(target.project, body.name, body.description)
    if body.visibility is not None:
        await target.projects.set_visibility(target.project, body.visibility)
    return project_view(target.project, target.caller, target.level)


@router.post("/projects/{project_id}/archive")
async def archive_project(target: OwnedDep, body: ArchiveIn) -> ProjectOut:
    if body.archived:
        await target.projects.archive(target.project)
    else:
        await target.projects.restore(target.project)
    return project_view(target.project, target.caller, target.level)


@router.delete("/projects/{project_id}", status_code=204)
async def remove_project(target: OwnedDep, wiki: WikiDep, session: SessionDep) -> Response:
    """仓库已经不存在的、使用已有仓库没成的才能移除：只删 Wiki 和用户中心里的记录。"""
    await target.projects.remove(target.project)
    await wiki.search(session).forget(target.id)
    await wiki.conversations(session).forget(target.id)
    return Response(status_code=204)


@router.post("/projects/{project_id}/checkout")
async def prepare_edit(
    target: EditableDep,
    wiki: WikiDep,
    session: SessionDep,
    x_thread_id: Annotated[str | None, Header(include_in_schema=False)] = None,
) -> PreparedOut:
    """准备修改：当场确认本人能改这个项目，给出仓库地址和分支。不能改时说明原因。

    signature 是提交时的署名：作者是提出要求的人；以数字员工为权限的智能体，edited_by 是它的名字。
    从对话里来的，记下是哪段对话，之后按对话列出它改了什么。
    """
    thread = thread_of(x_thread_id)
    if thread is not None:
        head = await target.projects.head(target.project)
        await wiki.conversations(session).prepare(thread, target.id, head.commit_id)
    at = await target.projects.checkout(target.caller, target.project, target.level)
    signed = await wiki.authors.on_behalf(target.caller)
    return {
        "project_id": at.project_uuid,
        "name": at.name,
        "level": at.level.code,
        "clone_url": at.clone_url,
        "ssh_url": at.ssh_url,
        "branch": at.branch,
        "signature": {
            "author_name": signed.author.name,
            "author_email": signed.author.email,
            "edited_by": signed.edited_by,
        },
    }


@router.get("/projects/{project_id}/clone")
async def clone_urls(target: OpenedDep) -> CheckoutOut:
    """在本机拉取用的地址。能看就能拉取，能不能推送由仓库判断。

    企业自己接入的仓库，第一次取地址时给本人开通账号和角色；没开通成回 409，message 是原因。
    """
    at = await target.projects.checkout(target.caller, target.project, target.level)
    return {
        "project_id": at.project_uuid,
        "name": at.name,
        "level": at.level.code,
        "clone_url": at.clone_url,
        "ssh_url": at.ssh_url,
        "branch": at.branch,
    }
