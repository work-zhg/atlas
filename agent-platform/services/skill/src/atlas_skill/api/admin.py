from __future__ import annotations

import mimetypes
from typing import Annotated, Literal

from atlas_base.context import current_locale
from fastapi import APIRouter, Depends, Query, Request, Response
from sqlalchemy import select

from ..access.control import AUDIT_VIEW, SKILL_REVIEW, SKILL_UPLOAD, Principal
from ..check.words import CHECK_ITEMS
from ..db.models import SkillAudit
from ..sample import SAMPLE_NAME, sample_package
from ..schemas import (
    AuditOut,
    CheckItemOut,
    DescriptionSourceOut,
    MarketInstalled,
    MarketSkillOut,
    MeOut,
    SkillDetailOut,
    SkillListOut,
    SkillVersionAdminOut,
    StatusChangeIn,
)
from .deps import (
    AccessDep,
    MarketServiceDep,
    SessionDep,
    SkillBoardDep,
    SkillServiceDep,
    current_principal,
    require_any,
    verified_tenant,
)

router = APIRouter(prefix="/api/v1", tags=["admin"], dependencies=[Depends(verified_tenant)])

SkillReader = Annotated[Principal, Depends(current_principal)]
SkillReviewer = Annotated[Principal, Depends(require_any(SKILL_REVIEW))]
Auditor = Annotated[Principal, Depends(require_any(AUDIT_VIEW))]


@router.get("/me")
async def me(principal: SkillReader) -> MeOut:
    """前端据此决定显不显示「技能」入口和各个按钮（只是体验，权限在各接口上）。"""
    return MeOut(
        uid=principal.user,
        can_upload=principal.has_any(SKILL_UPLOAD, SKILL_REVIEW),
        can_review=principal.has_any(SKILL_REVIEW),
        can_audit=principal.has_any(AUDIT_VIEW),
    )


@router.get("/check-items", response_model=list[CheckItemOut])
async def check_items(_: SkillReader) -> list[CheckItemOut]:
    """安全检查有哪些项，每项查什么、发现以后怎么处理。"""
    return CHECK_ITEMS


@router.get("/sample", response_class=Response)
async def sample(_: SkillReader) -> Response:
    """示例技能包，第一次上传的人照着改。"""
    return Response(
        content=sample_package(current_locale()),
        media_type="application/zip",
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{SAMPLE_NAME}"},
    )


@router.get("/skills", response_model=SkillListOut)
async def list_skills(request: Request, board: SkillBoardDep, access: AccessDep) -> SkillListOut:
    """技能列表：每个技能一条摘要，带上自己能看到的草稿。不分页：一个企业几十个，页面要整份排序、计数。"""
    listed = SkillListOut(skills=await board.skills())
    listed.people = await access.names(request.headers, listed.mentioned())
    return listed


@router.get("/skills/{slug}", response_model=SkillDetailOut)
async def get_skill(
    slug: str, request: Request, service: SkillServiceDep, access: AccessDep, _: SkillReader
) -> SkillDetailOut:
    """一个技能的全部已发布版本，带文件清单和检查结果；people 是里面各个用户编号的名字。"""
    detail = await service.detail(slug)
    detail.people = await access.names(request.headers, detail.mentioned())
    return detail


def _file_response(path: str, body: bytes) -> Response:
    media, _ = mimetypes.guess_type(path)
    if media is None or not (media.startswith("text/") or media in ("application/json",)):
        media = "text/plain"
    return Response(content=body, media_type=f"{media}; charset=utf-8")


@router.get("/skills/{slug}/versions/{version}/files/{path:path}", response_class=Response)
async def read_published_file(
    slug: str, version: int, path: str, service: SkillServiceDep, _: SkillReader
) -> Response:
    return _file_response(path, await service.read_file(slug, version, path))


@router.get("/skills/{slug}/description", response_model=DescriptionSourceOut)
async def description_source(slug: str, board: SkillBoardDep) -> DescriptionSourceOut:
    """写描述、测描述要看的内容。本人有草稿时给草稿的，否则给正在使用的版本的。"""
    return await board.description_source(slug)


@router.post("/skills/{slug}/versions/{version}/{action}", response_model=SkillVersionAdminOut)
async def change_status(
    slug: str,
    version: int,
    action: Literal["disable", "enable", "revoke"],
    service: SkillServiceDep,
    principal: SkillReviewer,
    body: StatusChangeIn | None = None,
) -> SkillVersionAdminOut:
    row = await service.change_status(
        slug, version, action=action, actor=principal.user, reason=body.reason if body else None
    )
    await service.session.commit()
    return SkillVersionAdminOut.model_validate(row, from_attributes=True)


@router.get("/market/skills", response_model=list[MarketSkillOut])
async def market(service: MarketServiceDep, _: SkillReader) -> list[MarketSkillOut]:
    """技能市场里能装的技能（产品自带的），带上本租户已经装了哪些版本。"""
    return await service.for_tenant()


@router.post("/market/skills/{slug}/install", response_model=MarketInstalled)
async def install(
    slug: str,
    service: MarketServiceDep,
    principal: SkillReviewer,
    version: Annotated[int | None, Query(ge=1)] = None,
) -> MarketInstalled:
    """把市场里的一个版本（缺省 = 最新的已发布版本）拷进本租户：之后就是本租户的技能。"""
    installed = await service.install(slug, version, actor=principal.user)
    await service.session.commit()
    return installed


@router.get("/audit", response_model=list[AuditOut])
async def list_audit(
    session: SessionDep,
    _: Auditor,
    target_kind: str | None = None,
    target_id: str | None = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
) -> list[AuditOut]:
    query = select(SkillAudit).order_by(SkillAudit.created_at.desc()).limit(limit)
    if target_kind:
        query = query.where(SkillAudit.target_kind == target_kind)
    if target_id:
        query = query.where(SkillAudit.target_id == target_id)
    rows = (await session.scalars(query)).all()
    return [AuditOut.model_validate(r, from_attributes=True) for r in rows]
