"""管理页用的接口（设计 §13.2）。浏览器经 API 网关 /skill 访问。

动作用 `/…/approve` 这种子路径而不是 `…:approve`：Starlette 的路径参数会把
冒号后的部分一起吞进去，写成冒号只会多一层手工解析。

★ 写操作在返回前提交（service.commit()）：调用方拿到 2xx 立刻去查就能查到；发布、被拒的草稿在
  提交之后才删。
"""

from __future__ import annotations

import mimetypes
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, Query, Response, UploadFile
from sqlalchemy import select

from ..access.control import AUDIT_VIEW, SKILL_REVIEW, SKILL_UPLOAD, Principal
from ..check.package import ScanBlocked
from ..check.service import PackageCheck
from ..db.models import SkillAudit
from ..schemas import (
    AuditOut,
    MarketInstalled,
    MarketSkillOut,
    MeOut,
    ReviewDecisionIn,
    SkillDetailOut,
    SkillSummaryOut,
    SkillVersionAdminOut,
    StatusChangeIn,
)
from ..versions.service import limits_of
from .deps import (
    MarketServiceDep,
    SessionDep,
    SkillServiceDep,
    current_principal,
    require_any,
    verified_tenant,
)

# ★ 先核对租户、进入它（deps.verified_tenant），之后的读写都按它自动过滤
router = APIRouter(prefix="/api/v1", tags=["admin"], dependencies=[Depends(verified_tenant)])

#: 按操作码鉴权（权限设计 §6.1）。查看目录不要操作码：在本应用可访问范围内就能看
#: （范围在用户中心设置，访问控制对范围外的人一律 403）。
#: ★ 编辑智能体时选技能走的是 Atlas 自己的目录（/v1/catalog/skills），不经这里
SkillReader = Annotated[Principal, Depends(current_principal)]
SkillUploader = Annotated[Principal, Depends(require_any(SKILL_UPLOAD, SKILL_REVIEW))]
SkillReviewer = Annotated[Principal, Depends(require_any(SKILL_REVIEW))]
Auditor = Annotated[Principal, Depends(require_any(AUDIT_VIEW))]


def _admin_out(row: object) -> SkillVersionAdminOut:
    return SkillVersionAdminOut.model_validate(row, from_attributes=True)


@router.get("/me")
async def me(principal: SkillReader) -> MeOut:
    """前端据此决定显不显示「技能」入口和各个按钮（只是体验，权限在各接口上）。"""
    return MeOut(
        uid=principal.user,
        can_upload=principal.has_any(SKILL_UPLOAD, SKILL_REVIEW),
        can_review=principal.has_any(SKILL_REVIEW),
        can_audit=principal.has_any(AUDIT_VIEW),
    )


# ───────────────────────────────────────────── 技能 · 读


@router.get("/skills", response_model=list[SkillSummaryOut])
async def list_skills(service: SkillServiceDep, principal: SkillReader) -> list[SkillSummaryOut]:
    """技能列表：每个技能一条摘要。不分页：一个企业几十个，页面要整份排序、计数。"""
    return await service.summaries(principal.user)


@router.get("/skills/{slug}", response_model=SkillDetailOut)
async def get_skill(slug: str, service: SkillServiceDep, _: SkillReader) -> SkillDetailOut:
    """一个技能的全部版本，带文件清单和检查结果。"""
    return await service.admin_detail(slug)


def _file_response(path: str, body: bytes) -> Response:
    media, _ = mimetypes.guess_type(path)
    if media is None or not (media.startswith("text/") or media in ("application/json",)):
        media = "text/plain"
    return Response(content=body, media_type=f"{media}; charset=utf-8")


@router.get("/skills/{slug}/versions/{version}/files/{path:path}", response_class=Response)
async def read_published_file(
    slug: str, version: int, path: str, service: SkillServiceDep, _: SkillReader
) -> Response:
    row = await service.version_for_view(slug=slug, version=version)
    return _file_response(path, await service.read_file(row, path))


@router.get("/skill-uploads/{upload_id}/files/{path:path}", response_class=Response)
async def read_upload_file(
    upload_id: UUID, path: str, service: SkillServiceDep, _: SkillReader
) -> Response:
    """审查人看待审查的包。"""
    row = await service.version_for_view(upload_id=upload_id)
    return _file_response(path, await service.read_file(row, path))


# ───────────────────────────────────────────── 技能 · 写


@router.post("/skills", response_model=SkillVersionAdminOut, status_code=201)
async def upload_skill(
    service: SkillServiceDep,
    principal: SkillUploader,
    file: Annotated[UploadFile, File(description="技能包 zip")],
    source: Annotated[Literal["tenant", "imported"], Form()] = "tenant",
    origin_url: Annotated[str | None, Form()] = None,
) -> SkillVersionAdminOut:
    limits = limits_of(service.settings)
    # ★ 先按上限读：请求体比上限还大就不必整个读进内存
    data = await file.read(limits.max_bytes + 1)
    if len(data) > limits.max_bytes:
        raise ScanBlocked("archive", [f"上传的 zip 超过 {limits.max_bytes} 字节"])
    pkg = PackageCheck.load_zip(data, limits)
    row = await service.ingest(pkg, source=source, actor=principal.user, origin_url=origin_url)
    await service.commit()
    return _admin_out(row)


@router.post("/skill-uploads/{upload_id}/approve", response_model=SkillVersionAdminOut)
async def approve(
    upload_id: UUID, body: ReviewDecisionIn, service: SkillServiceDep, principal: SkillReviewer
) -> SkillVersionAdminOut:
    row = await service.review(upload_id, reviewer=principal.user, approve=True, note=body.note)
    await service.commit()
    return _admin_out(row)


@router.post("/skill-uploads/{upload_id}/reject", response_model=SkillVersionAdminOut)
async def reject(
    upload_id: UUID, body: ReviewDecisionIn, service: SkillServiceDep, principal: SkillReviewer
) -> SkillVersionAdminOut:
    row = await service.review(upload_id, reviewer=principal.user, approve=False, note=body.note)
    await service.commit()
    return _admin_out(row)


@router.post("/skills/{slug}/versions/{version}/{action}", response_model=SkillVersionAdminOut)
async def change_status(
    slug: str,
    version: int,
    action: Literal["disable", "enable", "revoke", "rescan"],
    service: SkillServiceDep,
    principal: SkillReviewer,
    body: StatusChangeIn | None = None,
) -> SkillVersionAdminOut:
    if action == "rescan":
        row = await service.rescan(slug, version, actor=principal.user)
    else:
        row = await service.change_status(
            slug, version, action=action, actor=principal.user, reason=body.reason if body else None
        )
    await service.commit()
    return _admin_out(row)


# ───────────────────────────────────────────── 技能市场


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


# ───────────────────────────────────────────── 审计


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
