"""技能应用的对外契约。

★ 这是 atlas_agent **唯一**允许 import 的模块（import-linter）。所以它只依赖
  pydantic：import 它不该把 sqlalchemy / boto3 / fastapi 带进调用方。
★ 运行时用的模型（SkillVersionOut 等）字段只增不改；新增字段必须有默认值 ——
  运行时把它们永久缓存在磁盘上，旧缓存要能被新代码读回来。
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import AliasChoices, BaseModel, Field

__all__ = [
    "SKILL_SLUG_PATTERN",
    "VERSION_BATCH_MAX",
    "AuditOut",
    "MarketInstallIn",
    "MarketInstallReport",
    "MarketInstalled",
    "MarketSkillOut",
    "MarketSkipped",
    "MarketVersionOut",
    "ReviewDecisionIn",
    "RevokedSkill",
    "SkillCatalogItem",
    "SkillDetailOut",
    "SkillFile",
    "SkillStatus",
    "SkillSummaryOut",
    "SkillVersionAdminOut",
    "SkillVersionBrief",
    "SkillVersionOut",
    "SkillVersionRef",
    "SkillVersionSummary",
    "SkillVersionsIn",
    "StatusChangeIn",
]

SKILL_SLUG_PATTERN = r"^[a-z][a-z0-9-]{0,62}$"
#: 一次最多取多少个技能版本（带文件清单，单个就可能几十 KB）
VERSION_BATCH_MAX = 200

SkillStatus = Literal["pending_review", "rejected", "published", "disabled", "revoked"]
RuntimeSkillStatus = Literal["published", "disabled", "revoked"]
#: market = 从技能市场安装的（产品自带的技能，版本号与市场一致）
SkillSource = Literal["builtin", "tenant", "imported", "market"]


# ───────────────────────────────────────────── 技能 · 运行时视角


class SkillFile(BaseModel):
    path: str
    size: int
    sha256: str
    executable: bool = False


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
    scan_result: dict[str, Any] = Field(default_factory=dict)
    reviewed_by: str | None = None
    reviewed_at: datetime | None = None
    published_by: str | None = None
    published_at: datetime | None = None
    status_reason: str | None = None
    #: 对象存储里的目录（运行时从这里拷进使用者的技能目录）。多租户以后第一层是租户，
    #: 运行时不再自己拼路径。旧缓存里没有它：为空时按多租户之前的 _skills/{slug}/{version}/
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


# ───────────────────────────────────────────── 技能 · 管理视角


class SkillVersionAdminOut(BaseModel):
    """管理页看到的版本：含审查中 / 被拒的上传（运行时拿不到这些）。"""

    #: 上传 id（库里版本的 uuid 逻辑主键）
    id: UUID = Field(validation_alias=AliasChoices("uuid", "id"))
    slug: str
    version: int | None
    status: SkillStatus
    description: str
    frontmatter: dict[str, Any] = Field(default_factory=dict)
    content_hash: str
    size_bytes: int
    file_count: int
    has_scripts: bool
    files: list[SkillFile] = Field(default_factory=list)
    scan_result: dict[str, Any] = Field(default_factory=dict)
    uploaded_by: str
    reviewed_by: str | None = None
    reviewed_at: datetime | None = None
    review_note: str | None = None
    status_reason: str | None = None
    published_by: str | None = None
    published_at: datetime | None = None
    created_at: datetime


class SkillVersionSummary(BaseModel):
    """列表里显示一个版本要用的几项（文件清单、检查结果在详情里）。"""

    id: UUID
    version: int | None
    status: SkillStatus
    description: str
    has_scripts: bool
    published_at: datetime | None = None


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
    #: 发布过的最新一版（可能已停用、下架）；还没发布过是空
    latest: SkillVersionSummary | None = None
    #: 等待审查的上传
    pending: SkillVersionSummary | None = None
    #: 我建的，或者我上传过它的某一版
    mine: bool = False


class SkillDetailOut(BaseModel):
    slug: str
    source: SkillSource
    origin_url: str | None = None
    created_by: str
    created_at: datetime
    latest: int | None = None
    versions: list[SkillVersionAdminOut] = Field(default_factory=list)


class ReviewDecisionIn(BaseModel):
    note: str = Field(min_length=1, max_length=4000)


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


# ───────────────────────────────────────────── 技能市场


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
    scan_result: dict[str, Any] = Field(default_factory=dict)
    status_reason: str | None = None
    published_by: str
    published_at: datetime


class MarketSkillOut(BaseModel):
    slug: str
    latest: int | None = None
    description: str | None = None
    versions: list[MarketVersionOut] = Field(default_factory=list)
    #: 本租户已经装了哪些版本（租户视角才有）
    installed: list[int] = Field(default_factory=list)


class MarketInstalled(BaseModel):
    slug: str
    version: int
    #: 这次拷进来的；False = 本租户早就装过这个版本
    copied: bool


class MarketSkipped(BaseModel):
    #: 清单里写的（slug 或 slug@版本）
    ref: str
    reason: str


class MarketInstallReport(BaseModel):
    """按清单装的结果：装上的（含早就装过的）、装不上的和原因。"""

    installed: list[MarketInstalled] = Field(default_factory=list)
    skipped: list[MarketSkipped] = Field(default_factory=list)


class MarketInstallIn(BaseModel):
    #: slug 或 slug@版本
    skills: list[str] = Field(min_length=1, max_length=64)
