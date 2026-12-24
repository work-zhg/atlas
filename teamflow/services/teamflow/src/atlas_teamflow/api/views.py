"""接口的输出形状：表行 → JSON。uuid 一律转字符串，时间是 ISO 8601（UTC）。"""

from __future__ import annotations

from datetime import datetime
from typing import Any, NotRequired, TypedDict
from uuid import UUID

from ..collab.models import Instruction, NodeSession
from ..inbox.models import Notification
from ..market.models import Category, MarketTemplate, MarketVersion
from ..process.models import Process, ProcessEvent, ProcessNode, ReviewRound, Submission, Vote
from ..process.repository import AgentStats
from ..projects.models import Project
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


def _t(v: datetime | None) -> str | None:
    return v.isoformat() if v else None


def _u(v: UUID | None) -> str | None:
    return str(v) if v else None


class TeamOut(TypedDict):
    id: str
    name: str
    description: str | None
    status: str
    version: int
    my_level: str | None
    created_at: str | None


def team_out(t: Team, level: str | None = None) -> TeamOut:
    return {
        "id": str(t.uuid),
        "name": t.name,
        "description": t.description,
        "status": t.status,
        "version": t.version,
        "my_level": level,
        "created_at": _t(t.created_at),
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
        "synced_at": _t(a.synced_at),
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
    published_at: str | None


class TemplateDraftOut(TypedDict):
    structure: dict[str, Any]
    rev: int
    base_version_no: int
    editor: str | None
    updated_at: str | None
    changed: bool


class TemplateOut(TypedDict):
    id: str
    team_id: str
    name: str
    description: str | None
    icon: str | None
    status: str
    latest_version_no: int
    origin: TemplateOrigin | None
    updated_at: str | None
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
        "updated_at": _t(t.updated_at),
    }
    if draft is not None:
        out["draft"] = {
            "structure": draft.structure,
            "rev": draft.rev,
            "base_version_no": draft.base_version_no,
            "editor": _u(draft.editor),
            "updated_at": _t(draft.updated_at),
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
                "published_at": _t(v.published_at),
            }
            for v in versions
        ]
    return out


class MarketOut(TypedDict):
    id: str
    name: str
    category: str
    category_name: str
    description: str
    who: str | None
    icon: str | None
    color: str | None
    status: str
    latest_version: int
    tenants: NotRequired[int]
    copies: NotRequired[int]
    version: NotRequired[int]
    draft: NotRequired[dict[str, Any]]
    published_at: NotRequired[str | None]
    structure: NotRequired[dict[str, Any]]


def market_out(
    t: MarketTemplate,
    latest: MarketVersion | None = None,
    *,
    maintainer: bool = False,
    stats: tuple[int, int] | None = None,
) -> MarketOut:
    out: MarketOut = {
        "id": str(t.uuid),
        "name": t.name,
        "category": t.category,
        "category_name": Category.parse(t.category).label,
        "description": t.description,
        "who": t.who,
        "icon": t.icon,
        "color": t.color,
        "status": t.status,
        "latest_version": t.latest_version,
    }
    if latest is not None:
        out["structure"] = latest.structure
        out["published_at"] = _t(latest.published_at)
    if maintainer:
        out["draft"] = t.draft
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
    status: str
    version: int
    created_at: str | None


def project_out(p: Project) -> ProjectOut:
    return {
        "id": str(p.uuid),
        "team_id": str(p.team_uuid),
        "name": p.name,
        "description": p.description,
        "status": p.status,
        "version": p.version,
        "created_at": _t(p.created_at),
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
    status: str
    started_by: str
    started_at: str | None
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
        "status": p.status,
        "started_by": str(p.started_by),
        "started_at": _t(p.created_at),
        "finished_at": _t(p.finished_at),
    }


class NodeOut(TypedDict):
    id: str
    name: str
    exec_role: str
    status: str
    round: int
    atlas_agent_id: str | None
    started_at: str | None
    passed_at: str | None


def node_out(n: ProcessNode) -> NodeOut:
    return {
        "id": n.node_id,
        "name": n.name,
        "exec_role": n.exec_role,
        "status": n.status,
        "round": n.round,
        "atlas_agent_id": n.atlas_agent_id,
        "started_at": _t(n.started_at),
        "passed_at": _t(n.passed_at),
    }


class SubmissionOut(TypedDict):
    id: str
    round: int
    paths: list[str]
    submitted_by: str
    submitted_at: str | None


def submission_out(s: Submission) -> SubmissionOut:
    return {
        "id": str(s.uuid),
        "round": s.round,
        "paths": list(s.paths),
        "submitted_by": str(s.submitted_by),
        "submitted_at": _t(s.created_at),
    }


class VoteOut(TypedDict):
    reviewer: str
    decision: str
    comment: str | None
    return_to: str | None
    at: str | None


class ReviewOut(TypedDict):
    id: str
    stage: str
    round: int
    roles: list[str]
    rule: str
    reviewers: list[str]
    submissions: list[str]
    status: str
    opened_at: str | None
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
        "status": r.status,
        "opened_at": _t(r.created_at),
        "closed_at": _t(r.closed_at),
        "votes": [
            {
                "reviewer": str(v.reviewer),
                "decision": v.decision,
                "comment": v.comment,
                "return_to": v.return_to,
                "at": _t(v.created_at),
            }
            for v in votes
        ],
    }


class SessionOut(TypedDict):
    thread_id: str | None
    atlas_agent_id: str | None
    state: str | None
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
    kind: str
    round: int
    author: str | None
    note: str | None
    status: str
    run_id: str | None
    sent_at: str | None
    last_error: str | None
    created_at: str | None


def instruction_out(i: Instruction) -> InstructionOut:
    return {
        "id": str(i.uuid),
        "kind": i.kind,
        "round": i.round,
        "author": _u(i.author),
        "note": i.note,
        "status": i.status,
        "run_id": i.atlas_run_id,
        "sent_at": _t(i.sent_at),
        "last_error": i.last_error,
        "created_at": _t(i.created_at),
    }


class EventOut(TypedDict):
    seq: int
    type: str
    node_id: str | None
    actor: str | None
    data: dict[str, Any]
    at: str | None


def event_out(e: ProcessEvent) -> EventOut:
    data = {k: v for k, v in e.data.items() if k != "to"}
    return {
        "seq": e.seq,
        "type": e.type,
        "node_id": e.node_id,
        "actor": _u(e.actor),
        "data": data,
        "at": _t(e.created_at),
    }


class NotificationOut(TypedDict):
    id: str
    text: str
    link: str
    read: bool
    at: str | None


def notification_out(n: Notification) -> NotificationOut:
    return {
        "id": str(n.uuid),
        "text": n.text,
        "link": n.link,
        "read": n.read_at is not None,
        #: 最近一次更新的时间（同一条流程的通知合成一条，显示最新的状态）
        "at": _t(n.updated_at),
    }
