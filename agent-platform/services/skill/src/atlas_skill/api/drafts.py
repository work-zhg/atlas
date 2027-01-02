from __future__ import annotations

from typing import Annotated

from atlas_tenancy import TenantScope
from fastapi import APIRouter, Depends, File, Form, Request, Response, UploadFile

from ..access.control import SKILL_REVIEW, SKILL_UPLOAD
from ..check.package import ScanBlocked
from ..check.service import PackageCheck
from ..db.models import SkillVersion
from ..i18n import t
from ..schemas import (
    DescriptionIn,
    DraftOut,
    FileTextIn,
    FixesIn,
    ReasonIn,
    SkillVersionAdminOut,
)
from ..versions.service import limits_of
from ..versions.status import CheckState
from .deps import (
    AccessDep,
    CheckRunnerDep,
    DraftServiceDep,
    SkillBoardDep,
    require_any,
    verified_tenant,
)

__all__ = ["router"]

CAN_UPLOAD = Depends(require_any(SKILL_UPLOAD, SKILL_REVIEW))
CAN_REVIEW = Depends(require_any(SKILL_REVIEW))

router = APIRouter(
    prefix="/api/v1/skills",
    tags=["drafts"],
    dependencies=[Depends(verified_tenant), CAN_UPLOAD],
)


class _Saved:
    def __init__(
        self,
        request: Request,
        drafts: DraftServiceDep,
        board: SkillBoardDep,
        access: AccessDep,
        runner: CheckRunnerDep,
    ) -> None:
        self._request, self._drafts = request, drafts
        self._board, self._access, self._runner = board, access, runner

    async def out(self, draft: SkillVersion) -> DraftOut:
        out = await self._board.draft(draft)
        out.people = await self._access.names(self._request.headers, out.mentioned())
        return out

    async def done(self, draft: SkillVersion) -> DraftOut:
        await self._drafts.commit()
        if draft.check_state == CheckState.PENDING:
            self._runner.kick(TenantScope.require(), draft.uuid)
        return await self.out(draft)


SavedDep = Annotated[_Saved, Depends()]


@router.post("", response_model=DraftOut, status_code=201)
async def upload(
    drafts: DraftServiceDep,
    saved: SavedDep,
    file: Annotated[UploadFile, File(description="技能包 zip")],
    slug: Annotated[str | None, Form(description="更新哪个技能；新技能不填")] = None,
) -> DraftOut:
    """上传技能包，存成草稿，在后台检查。自己已经有草稿时换成这一份。"""
    limits = limits_of(drafts.settings)
    data = await file.read(limits.max_bytes + 1)
    if len(data) > limits.max_bytes:
        raise ScanBlocked("archive", [t("upload.tooLarge", max_bytes=limits.max_bytes)])
    draft = await drafts.upload(PackageCheck.load_zip(data, limits), expected=slug)
    return await saved.done(draft)


@router.put("/{slug}/description", response_model=DraftOut)
async def describe(
    slug: str, body: DescriptionIn, drafts: DraftServiceDep, saved: SavedDep
) -> DraftOut:
    """改描述。没有草稿时从正在使用的版本建一份，只改描述，其余文件不变。"""
    return await saved.done(await drafts.describe(slug, body.text))


@router.get("/{slug}/draft", response_model=DraftOut)
async def read_draft(slug: str, drafts: DraftServiceDep, saved: SavedDep) -> DraftOut:
    """自己的草稿，或者技能管理员要审批的草稿。"""
    return await saved.out(await drafts.read(slug))


@router.delete("/{slug}/draft", status_code=204)
async def discard(slug: str, drafts: DraftServiceDep) -> None:
    """删除自己的草稿；技能管理员可以删除别人的。没有发布过的技能一起删除。"""
    await drafts.discard(slug)
    await drafts.commit()


@router.get("/{slug}/draft/files/{path:path}", response_class=Response)
async def read_draft_file(slug: str, path: str, drafts: DraftServiceDep) -> Response:
    return Response(
        content=await drafts.read_file(slug, path), media_type="text/plain; charset=utf-8"
    )


@router.put("/{slug}/draft/files/{path:path}", response_model=DraftOut)
async def edit_draft_file(
    slug: str, path: str, body: FileTextIn, drafts: DraftServiceDep, saved: SavedDep
) -> DraftOut:
    """改草稿里的一个文件，保存后只重新检查它。"""
    return await saved.done(await drafts.edit_file(slug, path, body.text))


@router.post("/{slug}/draft/fixes", response_model=DraftOut)
async def apply_fixes(
    slug: str, body: FixesIn, drafts: DraftServiceDep, saved: SavedDep
) -> DraftOut:
    """按建议修改几处风险。"""
    return await saved.done(await drafts.apply_fixes(slug, body.fixes))


@router.post("/{slug}/draft/recheck", response_model=DraftOut)
async def recheck(slug: str, drafts: DraftServiceDep, saved: SavedDep) -> DraftOut:
    """把没有查完的几项再查一次；已经有结果的不重做。"""
    return await saved.done(await drafts.recheck(slug))


@router.post("/{slug}/draft/submit", response_model=DraftOut)
async def submit(slug: str, body: ReasonIn, drafts: DraftServiceDep, saved: SavedDep) -> DraftOut:
    """有风险但不修改，写明理由申请审批。"""
    return await saved.done(await drafts.submit(slug, body.reason))


@router.post("/{slug}/draft/withdraw", response_model=DraftOut)
async def withdraw(slug: str, drafts: DraftServiceDep, saved: SavedDep) -> DraftOut:
    return await saved.done(await drafts.withdraw(slug))


@router.post("/{slug}/draft/approve", status_code=204, dependencies=[CAN_REVIEW])
async def approve(slug: str, drafts: DraftServiceDep) -> None:
    """批准没有修改的风险，由上传人发布。"""
    await drafts.approve(slug)
    await drafts.commit()


@router.post("/{slug}/draft/reject", status_code=204, dependencies=[CAN_REVIEW])
async def reject(slug: str, body: ReasonIn, drafts: DraftServiceDep) -> None:
    """不通过，写明要修改什么；草稿回到上传人手里。"""
    await drafts.reject(slug, body.reason)
    await drafts.commit()


@router.post("/{slug}/draft/publish", response_model=SkillVersionAdminOut)
async def publish(slug: str, drafts: DraftServiceDep) -> SkillVersionAdminOut:
    """发布：没有风险，或者风险都批准了才行。发布以后下一轮对话用新版本。"""
    row = await drafts.publish(slug)
    await drafts.commit()
    return SkillVersionAdminOut.model_validate(row, from_attributes=True)
