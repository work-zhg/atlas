"""接口的输出形状：表行 → JSON。uuid 一律转字符串，时间是 ISO 8601（UTC）。"""

from __future__ import annotations

from typing import Any, NotRequired, TypedDict
from uuid import UUID

from atlas_base import iso
from atlas_ucclient import Level, LevelName

from ..collab.models import (
    Instruction,
    InstructionKind,
    InstructionStatus,
    NodeSession,
    SessionState,
)
from ..db.base import ArchiveStatus
from ..inbox.models import Notification
from ..market.models import Category, MarketStatus, MarketTemplate, MarketVersion
from ..process.models import (
    Decision,
    Process,
    ProcessEvent,
    ProcessNode,
    ReviewRound,
    ReviewStage,
    Submission,
    Vote,
)
from ..process.repository import AgentStats
from ..process.status import NodeStatus, ProcessStatus, ReviewStatus
from ..projects.models import Project
from ..structure import ReviewRule, StructureOut, structure_out
from ..teams.agents import AgentCard
from ..teams.models import DigitalEmployee, Team
from ..templates.models import FlowTemplate, TemplateDraft, TemplateVersion

__all__ = [
    "agent_out",
    "card_out",
    "event_out",
    "instruction_out",
    "market_out",
    "node_out",
    "notification_out",
    "process_out",
    "project_out",
    "review_out",
    "session_out",
    "submission_out",
    "team_out",
    "template_out",
]


def _u(v: UUID | None) -> str | None:
    return str(v) if v else None


class TeamOut(TypedDict):
    id: str
    name: str
    description: str | None
    status: ArchiveStatus
    version: int
    my_level: LevelName | None
    created_at: str


def team_out(t: Team, level: Level | None = None) -> TeamOut:
    return {
        "id": str(t.uuid),
        "name": t.name,
        "description": t.description,
        "status": t.status,
        "version": t.version,
        "my_level": level.code if level is not None else None,
        "created_at": iso(t.created_at),
    }


class AgentOut(TypedDict):
    id: str
    atlas_agent_id: str
    name: str
    kind: str | None
    model: str | None
    description: str | None
    available: bool
    added_by: str
    synced_at: str | None
    stats: AgentStats


def agent_out(a: DigitalEmployee, stats: AgentStats | None = None) -> AgentOut:
    return {
        "id": str(a.uuid),
        "atlas_agent_id": a.atlas_agent_id,
        "name": a.name,
        "kind": a.kind,
        "model": a.model,
        "description": a.description,
        "available": a.available,
        "added_by": str(a.added_by),
        "synced_at": iso(a.synced_at),
        "stats": stats or {"working": 0, "passed": 0, "avg_rounds": None},
    }


class AgentCardOut(TypedDict):
    atlas_agent_id: str
    name: str
    kind: str
    model: str | None
    description: str | None
    skills: list[str]
    available: bool
    has_form_tools: bool


def card_out(c: AgentCard) -> AgentCardOut:
    return {
        "atlas_agent_id": c.atlas_agent_id,
        "name": c.name,
        "kind": c.kind,
        "model": c.model,
        "description": c.description,
        "skills": c.skills,
        "available": c.available,
        # 没挂 TeamFlow 的 MCP 服务：能干活，不能自己读、改流程表单（只提示）
        "has_form_tools": c.has_form_tools,
    }


class TemplateOrigin(TypedDict):
    market_template_id: str
    version: int


class TemplateVersionBrief(TypedDict):
    id: str
    version_no: int
    note: str | None
    published_by: str
    published_at: str


class TemplateDraftOut(TypedDict):
    structure: StructureOut
    rev: int
    base_version_no: int
    editor: str | None
    updated_at: str
    changed: bool


class TemplateOut(TypedDict):
    id: str
    team_id: str
    name: str
    description: str | None
    icon: str | None
    status: ArchiveStatus
    latest_version_no: int
    origin: TemplateOrigin | None
    updated_at: str
    versions: NotRequired[list[TemplateVersionBrief]]
    draft: NotRequired[TemplateDraftOut]


def template_out(
    t: FlowTemplate,
    draft: TemplateDraft | None = None,
    versions: list[TemplateVersion] | None = None,
    *,
    published: dict[str, Any] | None = None,
) -> TemplateOut:
    """published：最新发布版的结构，给了就算草稿有没有改过（changed）。"""
    out: TemplateOut = {
        "id": str(t.uuid),
        "team_id": str(t.team_uuid),
        "name": t.name,
        "description": t.description,
        "icon": t.icon,
        "status": t.status,
        "latest_version_no": t.latest_version_no,
        "origin": (
            {
                "market_template_id": str(t.origin.market_template_uuid),
                "version": t.origin.market_version,
            }
            if t.origin
            else None
        ),
        "updated_at": iso(t.updated_at),
    }
    if draft is not None:
        out["draft"] = {
            "structure": structure_out(draft.structure),
            "rev": draft.rev,
            "base_version_no": draft.base_version_no,
            "editor": _u(draft.editor),
            "updated_at": iso(draft.updated_at),
            # 和最新发布版不一样（没发布过的一律算改过）：页面据此显示「有未发布的修改」
            "changed": published is None or draft.structure != published,
        }
    if versions is not None:
        out["versions"] = [
            {
                "id": str(v.uuid),
                "version_no": v.version_no,
                "note": v.note,
                "published_by": str(v.published_by),
                "published_at": iso(v.published_at),
            }
            for v in versions
        ]
    return out


class MarketOut(TypedDict):
    id: str
    name: str
    category: Category
    category_name: str
    description: str
    who: str | None
    icon: str | None
    color: str | None
    status: MarketStatus
    latest_version: int
    tenants: NotRequired[int]
    copies: NotRequired[int]
    version: NotRequired[int]
    draft: NotRequired[StructureOut]
    published_at: NotRequired[str]
    structure: NotRequired[StructureOut]


def market_out(
    t: MarketTemplate,
    latest: MarketVersion | None = None,
    *,
    maintainer: bool = False,
    stats: tuple[int, int] | None = None,
) -> MarketOut:
    category = Category.parse(t.category)
    out: MarketOut = {
        "id": str(t.uuid),
        "name": t.name,
        "category": category,
        "category_name": category.label,
        "description": t.description,
        "who": t.who,
        "icon": t.icon,
        "color": t.color,
        "status": t.status,
        "latest_version": t.latest_version,
    }
    if latest is not None:
        out["structure"] = structure_out(latest.structure)
        out["published_at"] = iso(latest.published_at)
    if maintainer:
        out["draft"] = structure_out(t.draft)
        out["version"] = t.version
    if stats is not None:
        out["copies"] = stats[0]
        out["tenants"] = stats[1]
    return out


class ProjectOut(TypedDict):
    id: str
    team_id: str
    name: str
    description: str | None
    status: ArchiveStatus
    version: int
    created_at: str


def project_out(p: Project) -> ProjectOut:
    return {
        "id": str(p.uuid),
        "team_id": str(p.team_uuid),
        "name": p.name,
        "description": p.description,
        "status": p.status,
        "version": p.version,
        "created_at": iso(p.created_at),
    }


class ProcessOut(TypedDict):
    id: str
    no: int
    code: str
    title: str
    team_id: str
    project_id: str
    template_id: str
    template_version_id: str
    space_id: str
    status: ProcessStatus
    started_by: str
    started_at: str
    finished_at: str | None


def process_out(p: Process) -> ProcessOut:
    return {
        "id": str(p.uuid),
        "no": p.no,
        "code": f"F-{p.no}",
        "title": p.title,
        "team_id": str(p.team_uuid),
        "project_id": str(p.project_uuid),
        "template_id": str(p.template_uuid),
        "template_version_id": str(p.template_version_uuid),
        "space_id": str(p.space_uuid),
        "status": ProcessStatus(p.status),
        "started_by": str(p.started_by),
        "started_at": iso(p.created_at),
        "finished_at": iso(p.finished_at),
    }


class NodeOut(TypedDict):
    id: str
    name: str
    exec_role: str
    status: NodeStatus
    round: int
    atlas_agent_id: str | None
    started_at: str | None
    passed_at: str | None


def node_out(n: ProcessNode) -> NodeOut:
    return {
        "id": n.node_id,
        "name": n.name,
        "exec_role": n.exec_role,
        "status": NodeStatus(n.status),
        "round": n.round,
        "atlas_agent_id": n.atlas_agent_id,
        "started_at": iso(n.started_at),
        "passed_at": iso(n.passed_at),
    }


class SubmissionOut(TypedDict):
    id: str
    round: int
    paths: list[str]
    submitted_by: str
    submitted_at: str


def submission_out(s: Submission) -> SubmissionOut:
    return {
        "id": str(s.uuid),
        "round": s.round,
        "paths": list(s.paths),
        "submitted_by": str(s.submitted_by),
        "submitted_at": iso(s.created_at),
    }


class VoteOut(TypedDict):
    reviewer: str
    decision: Decision
    comment: str | None
    return_to: str | None
    at: str


class ReviewOut(TypedDict):
    id: str
    stage: ReviewStage
    round: int
    roles: list[str]
    rule: ReviewRule
    reviewers: list[str]
    submissions: list[str]
    status: ReviewStatus
    opened_at: str
    closed_at: str | None
    votes: list[VoteOut]


def review_out(r: ReviewRound, votes: list[Vote]) -> ReviewOut:
    return {
        "id": str(r.uuid),
        "stage": r.stage,
        "round": r.round,
        "roles": list(r.roles),
        "rule": r.rule,
        "reviewers": list(r.reviewers),
        "submissions": list(r.submissions),
        "status": ReviewStatus(r.status),
        "opened_at": iso(r.created_at),
        "closed_at": iso(r.closed_at),
        "votes": [
            {
                "reviewer": str(v.reviewer),
                "decision": v.decision,
                "comment": v.comment,
                "return_to": v.return_to,
                "at": iso(v.created_at),
            }
            for v in votes
        ],
    }


class SessionOut(TypedDict):
    thread_id: str | None
    atlas_agent_id: str | None
    state: SessionState | None
    taken_by: str | None
    last_run_id: str | None
    can_send: bool


def session_out(ns: NodeSession | None, *, can_send: bool) -> SessionOut:
    if ns is None:
        return {
            "thread_id": None,
            "atlas_agent_id": None,
            "state": None,
            "taken_by": None,
            "last_run_id": None,
            "can_send": False,
        }
    return {
        "thread_id": ns.atlas_thread_id,
        "atlas_agent_id": ns.atlas_agent_id,
        "state": ns.state,
        "taken_by": _u(ns.taken_by),
        "last_run_id": ns.last_run_id,
        "can_send": can_send,
    }


class InstructionOut(TypedDict):
    id: str
    kind: InstructionKind
    round: int
    author: str | None
    note: str | None
    status: InstructionStatus
    run_id: str | None
    sent_at: str | None
    last_error: str | None
    created_at: str


def instruction_out(i: Instruction) -> InstructionOut:
    return {
        "id": str(i.uuid),
        "kind": i.kind,
        "round": i.round,
        "author": _u(i.author),
        "note": i.note,
        "status": i.status,
        "run_id": i.atlas_run_id,
        "sent_at": iso(i.sent_at),
        "last_error": i.last_error,
        "created_at": iso(i.created_at),
    }


class EventOut(TypedDict):
    seq: int
    type: str
    node_id: str | None
    actor: str | None
    data: dict[str, Any]
    at: str


def event_out(e: ProcessEvent) -> EventOut:
    data = {k: v for k, v in e.data.items() if k != "to"}
    return {
        "seq": e.seq,
        "type": e.type,
        "node_id": e.node_id,
        "actor": _u(e.actor),
        "data": data,
        "at": iso(e.created_at),
    }


class NotificationOut(TypedDict):
    id: str
    text: str
    link: str
    read: bool
    at: str


def notification_out(n: Notification) -> NotificationOut:
    return {
        "id": str(n.uuid),
        "text": n.text,
        "link": n.link,
        "read": n.read_at is not None,
        #: 最近一次更新的时间（同一条流程的通知合成一条，显示最新的状态）
        "at": iso(n.updated_at),
    }
