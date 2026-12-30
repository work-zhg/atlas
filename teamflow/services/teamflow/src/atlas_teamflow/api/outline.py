from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Header, Request
from pydantic import BaseModel, Field

from ..outline.links import Links
from ..outline.projects import ProjectConfiguredOut, ProjectOutlineOut, ProjectOutlines, RoleIn
from ..outline.reach import Reach
from ..outline.search import OutlineSearch, SearchOut
from ..outline.shapes import FieldIn, OutlineEdit, StepIn
from ..outline.starts import FlowStartedOut, FlowStarts
from ..outline.templates import (
    TemplateChangedOut,
    TemplateCreatedOut,
    TemplateOutlineOut,
    TemplateOutlines,
    TemplateReleasedOut,
)
from .deps import AccessDep, PrincipalDep, ServicesDep

__all__ = ["router"]

router = APIRouter(prefix="/api/v1/outlines", tags=["outline"])


class Outlines:
    def __init__(
        self, request: Request, p: PrincipalDep, access: AccessDep, svc: ServicesDep
    ) -> None:
        settings = request.app.state.settings
        links = Links(lambda: settings.web_base_url)
        reach = Reach(p, access, svc.teams, svc.templates, svc.projects)
        self.search = OutlineSearch(
            reach, links, svc.teams, svc.templates, svc.projects, svc.market
        )
        self.templates = TemplateOutlines(
            svc.session, reach, links, svc.teams, svc.templates, svc.projects, svc.market
        )
        self.projects = ProjectOutlines(reach, links, svc.teams, svc.templates, svc.projects)
        self.starts = FlowStarts(reach, links, svc.teams, svc.projects, svc.process)


OutlinesDep = Annotated[Outlines, Depends()]
Thread = Annotated[str | None, Header(alias="X-Thread-Id", max_length=64)]


class TemplateNewIn(BaseModel):
    team: str
    name: str | None = None
    description: str | None = None
    from_market: str | None = None
    steps: list[StepIn] = Field(default_factory=list)
    fields: list[FieldIn] = Field(default_factory=list)


class TemplateEditIn(OutlineEdit):
    template: str
    rev: int
    name: str | None = None
    description: str | None = None


class TemplateReleaseIn(BaseModel):
    template: str
    rev: int
    note: str | None = None


class ProjectStaffIn(BaseModel):
    project: str
    template: str
    roles: list[RoleIn] = Field(default_factory=list)
    create_project: bool = False
    description: str | None = None


class FlowStartIn(BaseModel):
    project: str
    template: str
    title: str
    team: str | None = None
    form: dict[str, Any] = Field(default_factory=dict)


@router.get("/search")
async def search(o: OutlinesDep, q: str | None = None) -> SearchOut:
    """按关键词找我能看的团队、项目、模板，和流程市场里的模板；不写关键词只列我的团队。"""
    return await o.search.search(q)


@router.get("/template")
async def read_template(o: OutlinesDep, template: str) -> TemplateOutlineOut:
    """读一份模板的草稿，全部写名称；template 是模板名称或编排页的链接。"""
    return await o.templates.read(template)


@router.post("/templates")
async def create_template(
    body: TemplateNewIn, o: OutlinesDep, thread: Thread = None
) -> TemplateCreatedOut:
    """新建模板并一次写好内容，存成草稿；或从流程市场拷贝一份。

    同一段对话里已经建过同名的，返回那一份。"""
    return await o.templates.create(
        body.team,
        body.name,
        OutlineEdit(steps=body.steps, fields=body.fields),
        description=body.description,
        from_market=body.from_market,
        thread=thread or None,
    )


@router.patch("/template")
async def update_template(body: TemplateEditIn, o: OutlinesDep) -> TemplateChangedOut:
    """改草稿，只写要改的。rev 和现在的不一样就不保存，返回最新的内容。"""
    edit = OutlineEdit(**{name: getattr(body, name) for name in OutlineEdit.model_fields})
    return await o.templates.update(
        body.template, body.rev, edit, name=body.name, description=body.description
    )


@router.post("/template/publish")
async def publish_template(body: TemplateReleaseIn, o: OutlinesDep) -> TemplateReleasedOut:
    """发布草稿。只发布 rev 那一版；还有错误、草稿又被改过就不发布，写明原因。"""
    return await o.templates.publish(body.template, body.rev, body.note)


@router.get("/project")
async def read_project(o: OutlinesDep, project: str, team: str | None = None) -> ProjectOutlineOut:
    """读一个项目：用着哪些模板，每个角色配了谁、还缺什么，发起要填什么，可以选谁。"""
    return await o.projects.read(project, team)


@router.post("/project/roles")
async def configure_project(body: ProjectStaffIn, o: OutlinesDep) -> ProjectConfiguredOut:
    """让项目用上这个模板，并给几个角色配人；有一个不行就整次不改。"""
    return await o.projects.configure(
        body.project,
        body.template,
        body.roles,
        create=body.create_project,
        description=body.description,
    )


@router.post("/processes")
async def start_flow(body: FlowStartIn, o: OutlinesDep, thread: Thread = None) -> FlowStartedOut:
    """发起流程。同一段对话里，同项目、同模板、同标题的已经发起过，返回那一条。"""
    return await o.starts.start(
        body.project,
        body.template,
        body.title,
        body.form,
        team_name=body.team,
        thread=thread or None,
    )
