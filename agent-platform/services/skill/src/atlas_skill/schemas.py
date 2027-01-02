from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from atlas_opsapi import OperatorName
from atlas_servicekit import Said
from pydantic import AliasChoices, BaseModel, Field

__all__ = [
    "SKILL_SLUG_PATTERN",
    "VERSION_BATCH_MAX",
    "AuditOut",
    "CheckItemOut",
    "CheckOut",
    "DescriptionIn",
    "DescriptionSourceOut",
    "DraftBrief",
    "DraftOut",
    "FileTextIn",
    "FindingOut",
    "FixIn",
    "FixesIn",
    "MarketInstallIn",
    "MarketInstallReport",
    "MarketInstalled",
    "MarketSkillOut",
    "MarketSkipped",
    "MarketVersionOut",
    "ReasonIn",
    "RevokedSkill",
    "SkillCatalogItem",
    "SkillDetailOut",
    "SkillFile",
    "SkillListOut",
    "SkillSummaryOut",
    "SkillVersionAdminOut",
    "SkillVersionBrief",
    "SkillVersionOut",
    "SkillVersionRef",
    "SkillVersionSummary",
    "SkillVersionsIn",
    "StatusChangeIn",
    "UnfinishedOut",
]

SKILL_SLUG_PATTERN = r"^[a-z][a-z0-9-]{0,62}$"
VERSION_BATCH_MAX = 200

RuntimeSkillStatus = Literal["published", "disabled", "revoked"]
DraftStageName = Literal["checking", "risky", "unfinished", "ready", "in_review"]
SkillSource = Literal["builtin", "tenant", "imported", "market"]


class SkillFile(BaseModel):
    path: str
    size: int
    sha256: str
    executable: bool = False
    kind: str = "doc"


class SkillVersionRef(BaseModel):
    slug: str = Field(min_length=1, max_length=64)
    version: int = Field(ge=1)


class SkillVersionsIn(BaseModel):
    refs: list[SkillVersionRef] = Field(max_length=VERSION_BATCH_MAX)


class SkillVersionOut(BaseModel):
    """一个已发布（含已停用 / 已下架）的技能版本。

    ★ 除 status / status_reason 外全部不可变：运行时据此永久缓存。
    """

    slug: str
    version: int
    status: RuntimeSkillStatus
    description: str
    content_hash: str
    size_bytes: int
    file_count: int
    has_scripts: bool
    files: list[SkillFile] = Field(default_factory=list)
    source: SkillSource = "builtin"
    reviewed_by: OperatorName | None = None
    reviewed_at: datetime | None = None
    published_by: OperatorName | None = None
    published_at: datetime | None = None
    status_reason: str | None = None
    storage_key: str | None = None


class SkillVersionBrief(BaseModel):
    version: int
    status: RuntimeSkillStatus


class SkillCatalogItem(BaseModel):
    """技能目录里的一项（编辑器选择器）。latest 只看 published。"""

    slug: str
    source: SkillSource
    latest: int | None = None
    description: str | None = None
    has_scripts: bool | None = None
    versions: list[SkillVersionBrief] = Field(default_factory=list)


class RevokedSkill(BaseModel):
    slug: str
    version: int
    reason: str | None = None
    at: datetime | None = None


class CheckItemOut(BaseModel):
    """一个检查项。hint 只提示，没有后面三段。"""

    id: str
    kind: Literal["risk", "hint"]
    name: Said
    covers: Said = Field(description="检查内容")
    title: Said | None = Field(default=None, description="发现以后怎么说")
    consequence: Said | None = Field(default=None, description="会造成什么后果")
    advice: Said | None = Field(default=None, description="修改建议")


class FindingOut(BaseModel):
    """检查发现的一处。text、fix 里的密钥和个人信息已经遮住；按建议修改时用服务端存的原文。"""

    id: str
    item: str
    kind: str
    path: str
    line: int
    text: str
    fix: str | None = None
    why: str | None = None
    by: Literal["rule", "model"] = "rule"


class UnfinishedOut(BaseModel):
    """没有查完的一项：文件太大，或者大模型不能用（reason 写明原因）。"""

    item: str
    path: str
    too_large: bool = False
    reason: Said | None = None


class CheckOut(BaseModel):
    """安全检查的结果。上线这套检查之前发布的版本没有记录，各项都是空的。"""

    risks: list[FindingOut] = Field(default_factory=list)
    approved: list[FindingOut] = Field(default_factory=list)
    hints: list[FindingOut] = Field(default_factory=list)
    unfinished: list[UnfinishedOut] = Field(default_factory=list)
    passed: list[str] = Field(default_factory=list)


class SkillVersionAdminOut(BaseModel):
    """管理页看到的一个已发布版本。"""

    id: UUID = Field(validation_alias=AliasChoices("uuid", "id"))
    slug: str
    version: int
    status: RuntimeSkillStatus
    description: str
    content_hash: str
    size_bytes: int
    file_count: int
    has_scripts: bool
    files: list[SkillFile] = Field(default_factory=list)
    check: CheckOut = Field(
        default_factory=CheckOut, validation_alias=AliasChoices("scan_result", "check")
    )
    uploaded_by: OperatorName
    reviewed_by: OperatorName | None = None
    reviewed_at: datetime | None = None
    status_reason: str | None = None
    published_by: OperatorName | None = None
    published_at: datetime | None = None
    created_at: datetime


class SkillVersionSummary(BaseModel):
    """列表里显示一个版本要用的几项（文件清单、检查结果在详情里）。"""

    id: UUID
    version: int
    status: RuntimeSkillStatus
    description: str
    has_scripts: bool
    published_at: datetime | None = None


class DraftBrief(BaseModel):
    """列表里的一份草稿。别人的草稿只有 by 和 updated_at，stage 是空的。"""

    by: str
    mine: bool = False
    updated_at: datetime
    stage: DraftStageName | None = None
    description: str | None = None
    risks: list[str] = Field(default_factory=list, description="有风险的检查项")
    risk_count: int = 0
    unfinished: list[str] = Field(default_factory=list, description="没有查完的检查项")
    reason: str | None = None
    submitted_at: datetime | None = None
    reviewed_by: str | None = None
    review_note: str | None = Field(default=None, description="审批没有通过时写的话")


class DraftOut(BaseModel):
    """一份草稿：走到哪一步、检查结果、文件清单。"""

    slug: str
    stage: DraftStageName
    origin: Literal["upload", "description"]
    description: str
    files: list[SkillFile] = Field(default_factory=list)
    uploaded_by: str
    updated_at: datetime
    mine: bool
    in_use: int | None = Field(default=None, description="正在使用的版本；没有发布过是空的")
    reason: str | None = None
    submitted_at: datetime | None = None
    reviewed_by: str | None = None
    reviewed_at: datetime | None = None
    review_note: str | None = Field(default=None, description="审批没有通过时写的话")
    checked: int = Field(description="已经查完几个文件")
    to_check: int
    check: CheckOut
    people: dict[str, str] = Field(
        default_factory=dict, description="上面出现的用户编号 → 名字；查不到的不在里面"
    )

    def mentioned(self) -> set[str]:
        return {who for who in (self.uploaded_by, self.reviewed_by) if who}


class DescriptionSourceOut(BaseModel):
    """写描述、测描述要看的内容。本人有草稿时是草稿的，否则是正在使用的版本的。"""

    slug: str
    description: str
    draft: bool
    manual: str = Field(description="说明文件的正文，不含开头的名称和描述")
    files: list[str] = Field(default_factory=list, description="其他文件的路径")
    editable: bool


class FixIn(BaseModel):
    path: str = Field(min_length=1, max_length=1024)
    id: str = Field(min_length=1, max_length=64)


class FixesIn(BaseModel):
    fixes: list[FixIn] = Field(min_length=1, max_length=500)


class FileTextIn(BaseModel):
    text: str


class DescriptionIn(BaseModel):
    text: str = Field(min_length=1, max_length=4000)


class ReasonIn(BaseModel):
    reason: str = Field(min_length=1, max_length=4000)


class MeOut(BaseModel):
    """当前登录人能做什么：页面据此显不显示入口和按钮（权限仍在各接口上判）。"""

    uid: str
    can_upload: bool
    can_review: bool
    can_audit: bool


class SkillSummaryOut(BaseModel):
    """技能列表里的一项。全部版本、文件清单、检查结果用 GET /skills/{slug} 取。"""

    slug: str
    source: SkillSource
    latest: SkillVersionSummary | None = None
    draft: DraftBrief | None = None
    mine: bool = False
    editable: bool = Field(default=False, description="能不能更新它、优化它的描述")
    created_by: OperatorName


class SkillListOut(BaseModel):
    skills: list[SkillSummaryOut] = Field(default_factory=list)
    people: dict[str, str] = Field(
        default_factory=dict, description="上面出现的用户编号 → 名字；查不到的不在里面"
    )

    def mentioned(self) -> set[str]:
        found = {str(s.created_by) for s in self.skills}
        for draft in (s.draft for s in self.skills if s.draft is not None):
            found |= {who for who in (draft.by, draft.reviewed_by) if who}
        return found


class SkillDetailOut(BaseModel):
    slug: str
    source: SkillSource
    origin_url: str | None = None
    created_by: OperatorName
    created_at: datetime
    latest: int | None = None
    versions: list[SkillVersionAdminOut] = Field(default_factory=list)
    people: dict[str, str] = Field(
        default_factory=dict, description="上面出现的用户编号 → 名字；查不到的不在里面"
    )

    def mentioned(self) -> set[str]:
        found = {self.created_by}
        for v in self.versions:
            found |= {who for who in (v.uploaded_by, v.reviewed_by, v.published_by) if who}
        return found


class StatusChangeIn(BaseModel):
    reason: str | None = Field(default=None, max_length=4000)


class AuditOut(BaseModel):
    id: UUID = Field(validation_alias=AliasChoices("uuid", "id"))
    at: datetime = Field(validation_alias=AliasChoices("created_at", "at"))
    actor: str
    action: str
    target_kind: str
    target_id: str
    detail: dict[str, Any] = Field(default_factory=dict)


class MarketVersionOut(BaseModel):
    """技能市场里的一个版本。"""

    slug: str
    version: int
    status: Literal["published", "revoked"]
    description: str
    content_hash: str
    size_bytes: int
    file_count: int
    has_scripts: bool
    files: list[SkillFile] = Field(default_factory=list)
    check: CheckOut = Field(
        default_factory=CheckOut, validation_alias=AliasChoices("scan_result", "check")
    )
    status_reason: str | None = None
    published_by: OperatorName
    published_at: datetime


class MarketSkillOut(BaseModel):
    slug: str
    latest: int | None = None
    description: str | None = None
    versions: list[MarketVersionOut] = Field(default_factory=list)
    installed: list[int] = Field(default_factory=list)


class MarketInstalled(BaseModel):
    slug: str
    version: int
    copied: bool


class MarketSkipped(BaseModel):
    ref: str
    reason: str
    translations: dict[str, dict[str, str]] = Field(default_factory=dict)


class MarketInstallReport(BaseModel):
    """按清单装的结果：装上的（含早就装过的）、装不上的和原因。"""

    installed: list[MarketInstalled] = Field(default_factory=list)
    skipped: list[MarketSkipped] = Field(default_factory=list)


class MarketInstallIn(BaseModel):
    skills: list[str] = Field(min_length=1, max_length=64)
