from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any
from uuid import UUID

from atlas_base import said
from atlas_kube import KubeError
from atlas_opsapi import OperatorStamp
from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field

from ..db.models import SandboxTemplate
from ..deps import SessionDep
from ..errors import AppError, Conflict, DependencyUnavailable, NotFound
from ..i18n import t
from ..sandbox.base.lifecycle.templates import (
    SandboxTemplates,
    TemplateConflict,
    TemplateNotFound,
    TemplatePublisher,
    TemplateRejected,
)

RuntimeEnvOps = APIRouter(prefix="/sandbox-templates", tags=["ops"])


async def _operator(request: Request) -> OperatorStamp:
    return await request.app.state.ops_guard.verify(request)


Operator = Annotated[OperatorStamp, Depends(_operator)]

_NOBODY = UUID(int=0)


def _by(op: OperatorStamp) -> UUID:
    return op.operator_uuid or _NOBODY


class InvalidTemplate(AppError):
    status_code = 422
    code = "INVALID_TEMPLATE"


class TemplateIn(BaseModel):
    code: str = Field(min_length=1, max_length=63)
    description: str = Field(default="", max_length=2000)
    server: str = Field(min_length=1, max_length=63)
    yaml: str = Field(min_length=1, max_length=64_000)


class RevisionIn(BaseModel):
    yaml: str = Field(min_length=1, max_length=64_000)
    description: str | None = Field(default=None, max_length=2000)


class TemplateOut(BaseModel):
    template_uuid: UUID
    code: str
    description: str
    server: str
    version: int
    published_version: int | None
    published_at: datetime | None
    updated_by: UUID


class TemplateDetailOut(TemplateOut):
    yaml: str
    published_sha: str | None
    drifted: bool | None = None


def _publisher(request: Request) -> TemplatePublisher | None:
    return getattr(request.app.state, "template_publisher", None)


Publisher = Annotated[TemplatePublisher | None, Depends(_publisher)]


def _out(t: SandboxTemplate) -> TemplateOut:
    return TemplateOut(
        template_uuid=t.template_uuid,
        code=t.code,
        description=t.description,
        server=t.server,
        version=t.version,
        published_version=t.published_version,
        published_at=t.published_at,
        updated_by=t.updated_by_uuid,
    )


def _detail(t: SandboxTemplate, drifted: bool | None) -> TemplateDetailOut:
    return TemplateDetailOut(
        **_out(t).model_dump(), yaml=t.yaml, published_sha=t.published_sha, drifted=drifted
    )


async def _call[T](coro: Any) -> T:
    try:
        return await coro
    except TemplateRejected as exc:
        raise InvalidTemplate(said(exc)) from exc
    except TemplateNotFound as exc:
        raise NotFound(said(exc)) from exc
    except TemplateConflict as exc:
        raise Conflict(said(exc)) from exc
    except KubeError as exc:
        raise DependencyUnavailable(t("ops.publishFailed", exc=exc)) from exc


@RuntimeEnvOps.get("", response_model=list[TemplateOut])
async def list_templates(
    session: SessionDep, _: Operator, publisher: Publisher
) -> list[TemplateOut]:
    return [_out(t) for t in await SandboxTemplates(session, publisher).list()]


@RuntimeEnvOps.get("/{code}", response_model=TemplateDetailOut)
async def get_template(
    code: str, session: SessionDep, _: Operator, publisher: Publisher
) -> TemplateDetailOut:
    templates = SandboxTemplates(session, publisher)
    template: SandboxTemplate = await _call(templates.get(code))
    try:
        drifted = await templates.drifted(code)
    except KubeError:
        drifted = None
    return _detail(template, drifted)


@RuntimeEnvOps.post("", response_model=TemplateDetailOut, status_code=201)
async def create_template(
    body: TemplateIn, session: SessionDep, op: Operator, publisher: Publisher
) -> TemplateDetailOut:
    template: SandboxTemplate = await _call(
        SandboxTemplates(session, publisher).create(
            body.code, body.description, body.server, body.yaml, by=_by(op)
        )
    )
    await session.commit()
    await session.refresh(template)
    return _detail(template, None)


@RuntimeEnvOps.put("/{code}", response_model=TemplateDetailOut)
async def revise_template(
    code: str, body: RevisionIn, session: SessionDep, op: Operator, publisher: Publisher
) -> TemplateDetailOut:
    templates = SandboxTemplates(session, publisher)
    await _call(templates.revise(code, body.yaml, body.description, by=_by(op)))
    await session.commit()
    template = await templates.get(code)
    await session.refresh(template)
    return _detail(template, None)


@RuntimeEnvOps.post("/{code}/publish", response_model=TemplateDetailOut)
async def publish_template(
    code: str, session: SessionDep, op: Operator, publisher: Publisher
) -> TemplateDetailOut:
    template: SandboxTemplate = await _call(
        SandboxTemplates(session, publisher).publish(code, by=_by(op))
    )
    await session.commit()
    await session.refresh(template)
    return _detail(template, False)
