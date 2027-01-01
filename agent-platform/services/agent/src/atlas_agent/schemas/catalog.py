from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from atlas_servicekit import Said
from atlas_skill.schemas import SkillSource, SkillVersionBrief
from pydantic import BaseModel, Field

from ..providers.mcp.review import ReviewStatus

type McpToolChange = Literal["added", "description", "schema"]
type McpServerState = Literal["ok", "changed", "stale", "error", "disabled"]


class SkillReference(BaseModel):
    agent_id: UUID
    agent_slug: str
    agent_name: str
    agent_version: int
    subagent: str | None = None
    skill_version: int
    active_threads: int = 0


class SkillListItem(BaseModel):
    slug: str
    source: SkillSource
    latest: int | None = None
    description: str | None = None
    has_scripts: bool | None = None
    versions: list[SkillVersionBrief] = Field(default_factory=list)
    references: int = 0
    loads_7d: int = 0
    tools: int = Field(default=0, description="选了它会一起装上几个工具")
    tool_tokens: int = Field(default=0, description="这些工具的说明有多少 token（估算）")


class SkillListOut(BaseModel):
    directory_configured: bool
    data: list[SkillListItem]


class SkillReferencesOut(BaseModel):
    data: list[SkillReference]


class SkillUsageItem(BaseModel):
    slug: str
    version: int
    agent_id: UUID
    loads: int
    completed_runs: int


class SkillUsageOut(BaseModel):
    days: int
    data: list[SkillUsageItem]


class McpToolOut(BaseModel):
    name: str
    id: str
    model_name: str | None
    description: str
    digest: str
    issues: list[str] = Field(default_factory=list)
    review_status: ReviewStatus
    change: McpToolChange | None = None
    previous_description: str | None = None


class McpServerSummary(BaseModel):
    name: str
    url: str
    transport: str
    credential_scope: str
    headers: dict[str, str]
    call_timeout_s: float | None
    enabled: bool
    review_required: bool
    status: McpServerState
    error: Said | None = None
    tools_count: int = 0
    invalid_tools: int = 0
    pending_review: int = 0
    content_hash: str | None = None
    fetched_at: datetime | None = None
    changed_at: datetime | None = None
    references: int = 0


class McpServerListOut(BaseModel):
    registry: str
    data: list[McpServerSummary]


class McpReferenceOut(BaseModel):
    """哪个智能体（或它的哪个子智能体）用了这个服务的哪些工具。"""

    agent_id: UUID
    agent_slug: str
    agent_name: str
    agent_version: int
    subagent: str | None = None
    tools: list[str]


class McpServerDetailOut(McpServerSummary):
    tools: list[McpToolOut] = Field(default_factory=list)
    removed_tools: list[str] = Field(default_factory=list)
    referenced_by: list[McpReferenceOut] = Field(default_factory=list)
