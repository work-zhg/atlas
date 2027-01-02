from __future__ import annotations

import hashlib
from datetime import UTC, date, datetime
from typing import Any, Literal
from uuid import UUID

from atlas_base import DEFAULT_TIMEZONE, SOURCE_LOCALE, uuid7
from atlas_engine.contracts import ApprovalMode, CallStatus, EntryKind
from atlas_engine.contracts.permission import ApprovalKind
from atlas_servicekit import (
    JSONType,
    JSONTypeNullable,
    SpokenJSON,
    SpokenText,
    UTCDateTime,
    UUIDType,
)
from atlas_tenancy import TenantOwned
from pydantic import SecretStr
from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    Index,
    Integer,
    LargeBinary,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from ..domain.workspace_layout import WORKSPACE_DIR_MAX, app_space_prefix
from ..sandbox.base.lifecycle.state import SandboxState
from .base import Base, TimestampMixin

type MessageRole = Literal["user", "assistant"]
type InputStatus = Literal["waiting", "returned"]
type TitleSource = Literal["pending", "generated", "fallback", "manual"]
type RegistrationState = Literal["registered", "failed", "delete_pending"]
type InstructionScope = Literal["tenant", "user"]
type DescriptionKind = Literal["skill", "tool", "service"]
type DescriptionState = Literal["queued", "running", "done", "unavailable"]
type DescriptionProblem = Literal["not_configured", "unavailable"]
type QuestionOrigin = Literal["system", "sibling", "user"]
type SuggestionState = Literal["none", "wanted", "ready", "no_better", "dismissed"]


def _pk() -> Mapped[int]:
    return mapped_column(BigInteger, primary_key=True, autoincrement=True)


def _logical_key() -> Mapped[UUID]:
    return mapped_column(UUIDType, nullable=False, default=uuid7)


class AppUser(TenantOwned, Base):
    __tablename__ = "app_user"

    id: Mapped[int] = _pk()
    user_uuid: Mapped[UUID] = _logical_key()
    name: Mapped[str] = mapped_column(Text, nullable=False)
    external_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    account: Mapped[str | None] = mapped_column(String(128), nullable=True)
    email: Mapped[str | None] = mapped_column(String(320), nullable=True)
    dept_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    dept_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    locale: Mapped[str] = mapped_column(
        String(16), nullable=False, default=SOURCE_LOCALE, server_default=SOURCE_LOCALE
    )
    timezone: Mapped[str] = mapped_column(
        String(64), nullable=False, default=DEFAULT_TIMEZONE, server_default=DEFAULT_TIMEZONE
    )
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default="active")
    last_seen_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    updated_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        UTCDateTime, server_default=func.now(), nullable=False
    )

    __table_args__ = (
        UniqueConstraint("user_uuid", name="uk_app_user_uuid"),
        Index(
            "ux_app_user_external_id",
            "tenant_uuid",
            "external_id",
            unique=True,
            postgresql_where=text("external_id IS NOT NULL"),
        ),
    )


class ModelCatalog(Base):
    __tablename__ = "model_catalog"

    id: Mapped[int] = _pk()
    model: Mapped[str] = mapped_column(String(128), nullable=False)
    provider: Mapped[str] = mapped_column(String(32), nullable=False)
    display_name: Mapped[str] = mapped_column(Text, nullable=False)
    context_window: Mapped[int] = mapped_column(Integer, nullable=False)
    max_output_tokens: Mapped[int] = mapped_column(Integer, nullable=False)
    supports_cache: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    min_cacheable_tokens: Mapped[int] = mapped_column(Integer, nullable=False)
    is_available: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    __table_args__ = (
        UniqueConstraint("model", name="uk_model_catalog_model"),
        CheckConstraint("context_window > 0", name="context_window_positive"),
        CheckConstraint("max_output_tokens > 0", name="max_output_positive"),
    )


class Agent(TenantOwned, Base, TimestampMixin):
    __tablename__ = "agent"

    id: Mapped[int] = _pk()
    agent_uuid: Mapped[UUID] = _logical_key()
    slug: Mapped[str] = mapped_column(String(128), nullable=False)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    avatar_key: Mapped[str] = mapped_column(String(32), nullable=False, server_default="general")
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default="draft")
    current_version_uuid: Mapped[UUID | None] = mapped_column(
        UUIDType,
        nullable=True,
    )
    created_by_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    auth_subject: Mapped[str] = mapped_column(String(8), nullable=False, server_default="user")
    digital_employee_uid: Mapped[UUID | None] = mapped_column(UUIDType, nullable=True)
    draft_spec: Mapped[dict | None] = mapped_column(JSONTypeNullable, nullable=True)
    draft_updated_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    draft_rev: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    draft_updated_by_uuid: Mapped[UUID | None] = mapped_column(UUIDType, nullable=True)

    __table_args__ = (
        UniqueConstraint("agent_uuid", name="uk_agent_uuid"),
        UniqueConstraint("tenant_uuid", "slug", name="uq_agent_tenant_slug"),
        CheckConstraint("status IN ('draft','enabled','archived')", name="status_enum"),
        CheckConstraint("auth_subject IN ('user','agent')", name="auth_subject_enum"),
    )

    @property
    def acts_as_itself(self) -> bool:
        return self.auth_subject == "agent"


class AgentVersion(TenantOwned, Base):
    __tablename__ = "agent_version"

    id: Mapped[int] = _pk()
    agent_version_uuid: Mapped[UUID] = _logical_key()
    agent_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    spec: Mapped[dict] = mapped_column(JSONType, nullable=False)
    created_by_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        UTCDateTime, server_default=func.now(), nullable=False
    )
    kind: Mapped[str] = mapped_column(String(16), nullable=False, server_default="release")
    note: Mapped[str] = mapped_column(Text, nullable=False, default="")

    __table_args__ = (
        UniqueConstraint("agent_version_uuid", name="uk_agent_version_uuid"),
        UniqueConstraint("agent_uuid", "version", name="uq_agent_version"),
        CheckConstraint("kind IN ('release','preview')", name="ck_agent_version_kind"),
    )


def _creator(context: Any) -> Any:
    return context.get_current_parameters()["created_by_uuid"]


class Thread(TenantOwned, Base, TimestampMixin):
    __tablename__ = "thread"

    id: Mapped[int] = _pk()
    thread_uuid: Mapped[UUID] = _logical_key()
    agent_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    title: Mapped[str] = mapped_column(Text, nullable=False, default="")
    title_source: Mapped[TitleSource] = mapped_column(
        String(16), nullable=False, server_default="pending"
    )
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default="active")
    latest_state: Mapped[dict] = mapped_column(JSONType, nullable=False, default=dict)
    message_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    parent_thread_uuid: Mapped[UUID | None] = mapped_column(UUIDType, nullable=True)
    subagent_name: Mapped[str | None] = mapped_column(String(64), nullable=True)
    source_app: Mapped[str | None] = mapped_column(String(32), nullable=True)
    memory: Mapped[Literal["on", "off"]] = mapped_column(
        String(8), nullable=False, server_default="on"
    )
    approval_mode: Mapped[ApprovalMode | None] = mapped_column(String(8), nullable=True)
    model: Mapped[str | None] = mapped_column(String(128), nullable=True)
    created_by_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    root_thread_uuid: Mapped[UUID | None] = mapped_column(UUIDType, nullable=True)
    workspace_dir: Mapped[str] = mapped_column(String(WORKSPACE_DIR_MAX), nullable=False)
    owner_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False, default=_creator)
    owner_kind: Mapped[str] = mapped_column(String(8), nullable=False, server_default="user")
    app_workspace_uuid: Mapped[UUID | None] = mapped_column(UUIDType, nullable=True)
    platform_services: Mapped[list[str] | None] = mapped_column(JSONTypeNullable, nullable=True)
    device_uuid: Mapped[UUID | None] = mapped_column(UUIDType, nullable=True)
    device_project_dir: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    scheduled_task_uuid: Mapped[UUID | None] = mapped_column(UUIDType, nullable=True)

    @property
    def owned_by_agent(self) -> bool:
        return self.owner_kind == "agent"

    @property
    def space_prefix(self) -> str | None:
        if self.app_workspace_uuid is None or self.source_app is None:
            return None
        return app_space_prefix(self.source_app, self.app_workspace_uuid)

    @property
    def sandbox_thread_id(self) -> UUID:
        return self.root_thread_uuid or self.thread_uuid

    @property
    def stream_thread_id(self) -> UUID:
        return self.root_thread_uuid or self.thread_uuid

    def rename(self, title: str) -> None:
        self.title, self.title_source = title, "manual"

    def remember_mode(self, mode: ApprovalMode) -> None:
        self.approval_mode = mode

    def place_on(self, device_uuid: UUID, project_dir: str) -> None:
        self.device_uuid, self.device_project_dir = device_uuid, project_dir

    __table_args__ = (
        UniqueConstraint("thread_uuid", name="uk_thread_uuid"),
        Index("ix_thread_list", "status", text("updated_at DESC")),
        Index("ix_thread_owner_recent", "created_by_uuid", "updated_at", "thread_uuid"),
        Index("ix_thread_workspace_dir", "owner_uuid", "workspace_dir"),
        CheckConstraint("owner_kind IN ('user','agent')", name="owner_kind_enum"),
        Index(
            "ux_thread_subagent",
            "parent_thread_uuid",
            "subagent_name",
            unique=True,
            postgresql_where=text("subagent_name IS NOT NULL AND status = 'active'"),
        ),
        CheckConstraint(
            "title_source IN ('pending','generated','fallback','manual')",
            name="title_source_enum",
        ),
    )


class Device(TenantOwned, Base):
    __tablename__ = "device"

    id: Mapped[int] = _pk()
    device_uuid: Mapped[UUID] = _logical_key()
    owner_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False, default=_creator)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    is_default: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false"), default=False
    )
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default="active")
    os: Mapped[str | None] = mapped_column(String(64), nullable=True)
    connector_version: Mapped[str | None] = mapped_column(String(32), nullable=True)
    paired_at: Mapped[datetime] = mapped_column(
        UTCDateTime, nullable=False, server_default=func.now()
    )
    last_seen_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)

    def make_default(self) -> None:
        self.is_default = True

    def clear_default(self) -> None:
        self.is_default = False

    def seen(self, report: dict[str, Any], at: datetime) -> None:
        self.last_seen_at = at
        self.describe(report)

    def describe(self, report: dict[str, Any]) -> None:
        if report.get("os"):
            self.os = str(report["os"])[:64]
        if report.get("connector_version"):
            self.connector_version = str(report["connector_version"])[:32]

    def revoke(self, at: datetime) -> None:
        self.status, self.revoked_at = "revoked", at

    __table_args__ = (
        UniqueConstraint("device_uuid", name="uk_device_uuid"),
        UniqueConstraint("token_hash", name="uk_device_token_hash"),
        Index("ix_device_owner", "owner_uuid"),
        Index(
            "uk_device_default",
            "owner_uuid",
            unique=True,
            postgresql_where=text("is_default"),
        ),
        CheckConstraint("status IN ('active','revoked')", name="device_status_enum"),
    )


class AppWorkspace(TenantOwned, Base, TimestampMixin):
    __tablename__ = "app_workspace"

    id: Mapped[int] = _pk()
    space_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    app_code: Mapped[str] = mapped_column(String(32), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    prefix: Mapped[str] = mapped_column(String(255), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default="active")
    created_by_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    released_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)

    __table_args__ = (
        UniqueConstraint("space_uuid", name="uk_app_workspace_space"),
        CheckConstraint("status IN ('active','released')", name="status_enum"),
    )

    @property
    def released(self) -> bool:
        return self.status == "released"


class Message(TenantOwned, Base):
    __tablename__ = "message"

    id: Mapped[int] = _pk()
    message_uuid: Mapped[UUID] = _logical_key()
    thread_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    run_uuid: Mapped[UUID | None] = mapped_column(UUIDType, nullable=True)
    seq: Mapped[int] = mapped_column(Integer, nullable=False)
    kind: Mapped[EntryKind] = mapped_column(String(16), nullable=False)
    content: Mapped[list] = mapped_column(JSONType, nullable=False)
    protocol: Mapped[str | None] = mapped_column(String(32), nullable=True)
    model: Mapped[str | None] = mapped_column(String(128), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        UTCDateTime, default=lambda: datetime.now(UTC), nullable=False
    )

    @property
    def role(self) -> MessageRole:
        return "assistant" if self.kind == EntryKind.REPLY else "user"

    __table_args__ = (
        UniqueConstraint("message_uuid", name="uk_message_uuid"),
        UniqueConstraint("thread_uuid", "seq", name="uk_message_seq"),
        Index("ix_message_run", "run_uuid"),
        CheckConstraint("kind IN ('user','reply','results','notice','rewrite')", name="kind_enum"),
    )


class ToolCallRow(TenantOwned, Base, TimestampMixin):
    __tablename__ = "tool_call"

    id: Mapped[int] = _pk()
    run_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    thread_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    call_id: Mapped[str] = mapped_column(String(128), nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    tool: Mapped[str] = mapped_column(String(128), nullable=False)
    args: Mapped[dict] = mapped_column(JSONType, nullable=False)
    broken: Mapped[str | None] = mapped_column(Text, nullable=True)
    changes: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    status: Mapped[CallStatus] = mapped_column(String(16), nullable=False, server_default="open")
    mark: Mapped[dict | None] = mapped_column(JSONTypeNullable, nullable=True)
    result: Mapped[dict | None] = mapped_column(JSONTypeNullable, nullable=True)

    __table_args__ = (
        UniqueConstraint("run_uuid", "call_id", name="uk_tool_call"),
        Index("ix_tool_call_thread", "thread_uuid"),
        CheckConstraint("status IN ('open','started','done')", name="status_enum"),
    )


class PendingInput(TenantOwned, Base, TimestampMixin):
    __tablename__ = "pending_input"

    id: Mapped[int] = _pk()
    input_uuid: Mapped[UUID] = _logical_key()
    thread_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    run_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    created_by_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    content: Mapped[list] = mapped_column(JSONType, nullable=False)
    status: Mapped[InputStatus] = mapped_column(
        String(16), nullable=False, server_default="waiting", default="waiting"
    )

    __table_args__ = (
        UniqueConstraint("input_uuid", name="uk_pending_input_uuid"),
        Index("ix_pending_input_thread", "thread_uuid", "id"),
        Index("ix_pending_input_run", "run_uuid"),
        CheckConstraint("status IN ('waiting','returned')", name="status_enum"),
    )


class MessageFeedback(TenantOwned, Base):
    __tablename__ = "message_feedback"

    id: Mapped[int] = _pk()
    feedback_uuid: Mapped[UUID] = _logical_key()
    message_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    thread_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    run_uuid: Mapped[UUID | None] = mapped_column(UUIDType, nullable=True)
    user_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    rating: Mapped[str] = mapped_column(String(8), nullable=False)
    reasons: Mapped[list] = mapped_column(JSONType, nullable=False, default=list)
    comment: Mapped[str] = mapped_column(Text, nullable=False, default="")
    created_at: Mapped[datetime] = mapped_column(
        UTCDateTime, default=lambda: datetime.now(UTC), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime,
        default=lambda: datetime.now(UTC),
        onupdate=lambda: datetime.now(UTC),
        nullable=False,
    )

    __table_args__ = (
        UniqueConstraint("feedback_uuid", name="uk_message_feedback_uuid"),
        UniqueConstraint("message_uuid", "user_uuid", name="uk_message_feedback_user"),
        CheckConstraint("rating IN ('up','down')", name="ck_message_feedback_rating"),
        Index("ix_message_feedback_thread", "thread_uuid"),
    )


class Run(TenantOwned, Base):
    __tablename__ = "run"

    id: Mapped[int] = _pk()
    run_uuid: Mapped[UUID] = _logical_key()
    thread_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    agent_version_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    parent_run_uuid: Mapped[UUID | None] = mapped_column(UUIDType, nullable=True)
    root_run_uuid: Mapped[UUID | None] = mapped_column(UUIDType, nullable=True)
    depth: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    created_by_uuid: Mapped[UUID | None] = mapped_column(UUIDType, nullable=True)
    auth_uid: Mapped[UUID | None] = mapped_column(UUIDType, nullable=True)
    auth_subject: Mapped[str | None] = mapped_column(String(8), nullable=True)
    status: Mapped[str] = mapped_column(String(24), nullable=False, server_default="queued")
    waiting_on: Mapped[dict | None] = mapped_column(JSONType, nullable=True)
    awaiting_user: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )
    approval_mode: Mapped[ApprovalMode | None] = mapped_column(String(8), nullable=True)
    model: Mapped[str | None] = mapped_column(String(128), nullable=True)
    error_kind: Mapped[str | None] = mapped_column(String(48), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    error_message_text: Mapped[dict | None] = mapped_column(JSONTypeNullable, nullable=True)
    problem = SpokenText("error_message", "error_message_text")
    locale: Mapped[str | None] = mapped_column(String(16), nullable=True)
    timezone: Mapped[str | None] = mapped_column(String(64), nullable=True)
    last_seq: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    step_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    input_tokens: Mapped[int] = mapped_column(BigInteger, nullable=False, server_default=text("0"))
    output_tokens: Mapped[int] = mapped_column(BigInteger, nullable=False, server_default=text("0"))
    cache_read_tokens: Mapped[int] = mapped_column(
        BigInteger, nullable=False, server_default=text("0")
    )
    thinking_tokens: Mapped[int] = mapped_column(
        BigInteger, nullable=False, server_default=text("0")
    )
    total_tokens: Mapped[int] = mapped_column(BigInteger, nullable=False, server_default=text("0"))
    owner: Mapped[str | None] = mapped_column(String(64), nullable=True)
    lease_until: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    queued_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    claimed_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    takeovers: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    stalled_takeovers: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("0")
    )
    started_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        UTCDateTime, server_default=func.now(), nullable=False
    )

    __table_args__ = (
        UniqueConstraint("run_uuid", name="uk_run_uuid"),
        Index("ix_run_thread", "thread_uuid", text("created_at DESC")),
        Index("ix_run_parent", "parent_run_uuid"),
        Index("ix_run_root", "root_run_uuid"),
        Index("ix_run_queued", "status", "queued_at"),
        Index("ix_run_status_lease", "status", "lease_until"),
        Index("ix_run_finished", "finished_at"),
        Index(
            "ix_run_active",
            "status",
            postgresql_where=text("status IN ('queued','running','suspended')"),
        ),
        CheckConstraint(
            "status IN ('queued','running','succeeded','failed','cancelled',"
            "'interrupted','suspended')",
            name="status_enum",
        ),
    )


class RunEvent(TenantOwned, Base):
    __tablename__ = "run_event"

    id: Mapped[int] = _pk()
    event_uuid: Mapped[UUID] = _logical_key()
    thread_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    thread_seq: Mapped[int] = mapped_column(Integer, nullable=False)
    run_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    seq: Mapped[int] = mapped_column(Integer, nullable=False)
    ts: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
    type: Mapped[str] = mapped_column(String(48), nullable=False)
    depth: Mapped[int] = mapped_column(SmallInteger, nullable=False, server_default=text("0"))
    data: Mapped[dict] = mapped_column(SpokenJSON, nullable=False)

    __table_args__ = (
        UniqueConstraint("event_uuid", name="uk_run_event_uuid"),
        UniqueConstraint("thread_uuid", "thread_seq", name="uk_run_event_stream"),
        Index("ix_run_event_run", "run_uuid", "seq"),
    )


class RunState(TenantOwned, Base):
    __tablename__ = "run_state"

    id: Mapped[int] = _pk()
    run_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    key: Mapped[str] = mapped_column(String(64), nullable=False)
    value: Mapped[Any] = mapped_column(JSONType, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime, server_default=func.now(), onupdate=func.now(), nullable=False
    )

    __table_args__ = (UniqueConstraint("run_uuid", "key", name="uk_run_state_key"),)


class Approval(TenantOwned, Base):
    __tablename__ = "approval"

    id: Mapped[int] = _pk()
    approval_uuid: Mapped[UUID] = _logical_key()
    run_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    tool_name: Mapped[str] = mapped_column(String(128), nullable=False)
    args: Mapped[dict] = mapped_column(JSONType, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default="pending")
    tool_call_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    kind: Mapped[ApprovalKind] = mapped_column(String(8), nullable=False, server_default="tool")
    source: Mapped[str | None] = mapped_column(String(24), nullable=True)
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    reason_text: Mapped[dict | None] = mapped_column(JSONTypeNullable, nullable=True)
    grounds = SpokenText("reason", "reason_text")
    outcome: Mapped[dict | None] = mapped_column(JSONType, nullable=True)
    execution_modes: Mapped[list | None] = mapped_column(JSONType, nullable=True)
    decided_by_uuid: Mapped[UUID | None] = mapped_column(UUIDType, nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        UTCDateTime, server_default=func.now(), nullable=False
    )

    __table_args__ = (
        UniqueConstraint("approval_uuid", name="uk_approval_uuid"),
        UniqueConstraint("run_uuid", "tool_call_id", name="uk_approval_call"),
        Index("ix_approval_run_status", "run_uuid", "status"),
        CheckConstraint(
            "status IN ('pending','approved','rejected','expired')", name="status_enum"
        ),
    )


class ThreadContext(TenantOwned, Base, TimestampMixin):
    __tablename__ = "thread_context"

    id: Mapped[int] = _pk()
    thread_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    opening: Mapped[dict[str, Any] | None] = mapped_column(JSONTypeNullable, nullable=True)
    compact_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    compacted_to: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    loaded: Mapped[dict[str, Any] | None] = mapped_column(JSONTypeNullable, nullable=True)

    def compacted(self, to: int) -> None:
        self.compacted_to = to
        self.compact_count = (self.compact_count or 0) + 1

    __table_args__ = (UniqueConstraint("thread_uuid", name="uk_thread_context_thread"),)


class CliSession(TenantOwned, Base, TimestampMixin):
    __tablename__ = "cli_session"

    id: Mapped[int] = _pk()
    thread_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    agent_session_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    bridge_instance: Mapped[str | None] = mapped_column(String(64), nullable=True)
    acked_seq: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))

    __table_args__ = (UniqueConstraint("thread_uuid", name="uk_cli_session_thread"),)


class SkillUsageDaily(TenantOwned, Base):
    __tablename__ = "skill_usage_daily"

    id: Mapped[int] = _pk()
    day: Mapped[date] = mapped_column(Date, nullable=False)
    slug: Mapped[str] = mapped_column(String(63), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    agent_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    loads: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    completed_runs: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))

    __table_args__ = (
        UniqueConstraint("day", "slug", "version", "agent_uuid", name="uk_skill_usage_daily_key"),
    )


class ThreadMemory(TenantOwned, Base):
    __tablename__ = "thread_memory"

    id: Mapped[int] = _pk()
    thread_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    registered_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    snapshot: Mapped[dict | None] = mapped_column(JSONType, nullable=True)
    known: Mapped[dict | None] = mapped_column(JSONType, nullable=True)
    backfill_upto: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    backfill_seen: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    backfill_failures: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("0")
    )
    backfill_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime, server_default=func.now(), onupdate=func.now(), nullable=False
    )

    __table_args__ = (UniqueConstraint("thread_uuid", name="uk_thread_memory_thread"),)


class MemoryUserSetting(TenantOwned, Base):
    __tablename__ = "memory_user_setting"

    id: Mapped[int] = _pk()
    user_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    paused: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    epoch: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime, server_default=func.now(), onupdate=func.now(), nullable=False
    )

    __table_args__ = (UniqueConstraint("user_uuid", name="uk_memory_user_setting_user"),)


class MemoryBackfill(TenantOwned, Base):
    __tablename__ = "memory_backfill"

    id: Mapped[int] = _pk()
    memory_backfill_uuid: Mapped[UUID] = _logical_key()
    thread_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    user_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    written: Mapped[list] = mapped_column(JSONType, nullable=False, default=list)
    split: Mapped[list] = mapped_column(JSONType, nullable=False, default=list)
    created_at: Mapped[datetime] = mapped_column(
        UTCDateTime, server_default=func.now(), nullable=False
    )
    seen_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)

    __table_args__ = (
        UniqueConstraint("memory_backfill_uuid", name="uk_memory_backfill_uuid"),
        Index("ix_memory_backfill_user", "user_uuid", "created_at"),
    )


class ServiceModel(TenantOwned, Base):
    __tablename__ = "service_model"

    id: Mapped[int] = _pk()
    purpose: Mapped[str] = mapped_column(String(32), nullable=False)
    client_type: Mapped[str] = mapped_column(String(64), nullable=False)
    client_code: Mapped[str] = mapped_column(String(128), nullable=False)
    model: Mapped[str] = mapped_column(String(128), nullable=False)
    updated_by_uuid: Mapped[UUID | None] = mapped_column(UUIDType, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime, server_default=func.now(), onupdate=func.now(), nullable=False
    )

    __table_args__ = (UniqueConstraint("tenant_uuid", "purpose", name="uk_service_model_purpose"),)


class Instruction(TenantOwned, Base):
    __tablename__ = "instruction"

    id: Mapped[int] = _pk()
    scope: Mapped[InstructionScope] = mapped_column(String(16), nullable=False)
    owner_id: Mapped[str] = mapped_column(String(64), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    updated_by_uuid: Mapped[UUID | None] = mapped_column(UUIDType, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime, server_default=func.now(), nullable=False
    )

    __table_args__ = (
        UniqueConstraint("tenant_uuid", "scope", "owner_id", name="uk_instruction_owner"),
        CheckConstraint("scope IN ('tenant','user')", name="scope_enum"),
    )


def template_sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


class SandboxTemplate(Base, TimestampMixin):
    __tablename__ = "sandbox_template"

    id: Mapped[int] = _pk()
    template_uuid: Mapped[UUID] = _logical_key()
    code: Mapped[str] = mapped_column(String(63), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    server: Mapped[str] = mapped_column(String(63), nullable=False)
    version: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1, server_default=text("1")
    )
    yaml: Mapped[str] = mapped_column(Text, nullable=False)
    published_version: Mapped[int | None] = mapped_column(Integer, nullable=True)
    published_sha: Mapped[str | None] = mapped_column(String(64), nullable=True)
    published_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    updated_by_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)

    __table_args__ = (
        UniqueConstraint("template_uuid", name="uk_sandbox_template_uuid"),
        UniqueConstraint("code", name="uk_sandbox_template_code"),
        UniqueConstraint("server", name="uk_sandbox_template_server"),
    )

    def revise(self, text: str, description: str | None, *, by: UUID) -> int:
        self.yaml = text
        if description is not None:
            self.description = description
        self.version += 1
        self.updated_by_uuid = by
        return self.version

    def mark_published(self, version: int, sha: str, *, at: datetime, by: UUID) -> None:
        self.published_version, self.published_sha, self.published_at = version, sha, at
        self.updated_by_uuid = by

    def sha(self) -> str:
        return template_sha(self.yaml)


class SandboxInstance(TenantOwned, Base, TimestampMixin):
    __tablename__ = "sandbox_instance"

    id: Mapped[int] = _pk()
    sandbox_uuid: Mapped[UUID] = _logical_key()
    external_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    template_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    template_version: Mapped[int] = mapped_column(Integer, nullable=False)
    state: Mapped[str] = mapped_column(
        String(16), nullable=False, default="Pending", server_default="Pending"
    )
    observed_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    access_token_kms: Mapped[str | None] = mapped_column(Text, nullable=True)
    service_token_kms: Mapped[str | None] = mapped_column(Text, nullable=True)
    _access_token: Mapped[str | None] = mapped_column("access_token", Text, nullable=True)
    _service_token: Mapped[str | None] = mapped_column("service_token", Text, nullable=True)

    __table_args__ = (
        UniqueConstraint("sandbox_uuid", name="uk_sandbox_instance_uuid"),
        UniqueConstraint("external_id", name="uk_sandbox_instance_external"),
        Index("ix_sandbox_instance_template", "template_uuid"),
    )

    @classmethod
    def register(
        cls,
        sandbox_uuid: UUID,
        *,
        template_uuid: UUID,
        template_version: int,
        access_token_kms: str,
        service_token_kms: str | None,
    ) -> SandboxInstance:
        return cls(
            sandbox_uuid=sandbox_uuid,
            template_uuid=template_uuid,
            template_version=template_version,
            state="Pending",
            created_at=datetime.now(UTC),
            access_token_kms=access_token_kms,
            service_token_kms=service_token_kms,
        )

    @property
    def sandbox_state(self) -> SandboxState:
        return SandboxState.parse(self.state)

    @property
    def legacy_access_token(self) -> SecretStr | None:
        return SecretStr(self._access_token) if self._access_token else None

    @property
    def legacy_service_token(self) -> SecretStr | None:
        return SecretStr(self._service_token) if self._service_token else None

    @property
    def has_service_token(self) -> bool:
        return bool(self.service_token_kms or self._service_token)

    def seal_service_token(self, ciphertext: str) -> None:
        self.service_token_kms, self._service_token = ciphertext, None

    def usable(self) -> bool:
        return self.external_id is not None and self.sandbox_state.usable

    def outdated(self, published: int | None) -> bool:
        return published is not None and self.template_version < published

    def observe(self, state: SandboxState, at: datetime) -> SandboxEvent | None:
        if state.value == self.state:
            return None
        self.state, self.observed_at = state.value, at
        return self.event("state_changed", at=at)

    def event(
        self,
        event_type: str,
        *,
        at: datetime,
        reason: str | None = None,
        detail: dict[str, Any] | None = None,
    ) -> SandboxEvent:
        return SandboxEvent(
            tenant_uuid=self.tenant_uuid,
            sandbox_uuid=self.sandbox_uuid,
            external_id=self.external_id,
            event_type=event_type,
            state=self.state,
            reason=reason,
            detail=detail or {},
            occurred_at=at,
        )


class SandboxEvent(TenantOwned, Base):
    __tablename__ = "sandbox_event"

    id: Mapped[int] = _pk()
    event_uuid: Mapped[UUID] = _logical_key()
    sandbox_uuid: Mapped[UUID | None] = mapped_column(UUIDType, nullable=True)
    external_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    event_type: Mapped[str] = mapped_column(String(32), nullable=False)
    state: Mapped[str | None] = mapped_column(String(16), nullable=True)
    reason: Mapped[str | None] = mapped_column(String(32), nullable=True)
    detail: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False, default=dict)
    occurred_at: Mapped[datetime] = mapped_column(
        UTCDateTime, server_default=func.now(), nullable=False
    )

    __table_args__ = (
        UniqueConstraint("event_uuid", name="uk_sandbox_event_uuid"),
        Index("ix_sandbox_event_sandbox", "sandbox_uuid", "occurred_at"),
        Index("ix_sandbox_event_external", "external_id"),
        Index("ix_sandbox_event_time", "occurred_at"),
    )


class SandboxAccountRow(TenantOwned, Base, TimestampMixin):
    __tablename__ = "sandbox_account"

    id: Mapped[int] = _pk()
    user_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    version: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )

    __table_args__ = (UniqueConstraint("user_uuid", name="uk_sandbox_account_user"),)


class UserSandboxRow(TenantOwned, Base, TimestampMixin):
    __tablename__ = "user_sandbox"

    id: Mapped[int] = _pk()
    sandbox_uuid: Mapped[UUID] = _logical_key()
    user_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    template_code: Mapped[str] = mapped_column(String(63), nullable=False)
    image: Mapped[str] = mapped_column(String(255), nullable=False)
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="creating", server_default="creating"
    )
    ready_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    share_key: Mapped[str | None] = mapped_column(String(512), nullable=True)

    __table_args__ = (
        UniqueConstraint("sandbox_uuid", name="uk_user_sandbox_uuid"),
        Index("ix_user_sandbox_user", "user_uuid"),
    )


class SandboxBindingRow(TenantOwned, Base):
    __tablename__ = "sandbox_binding"

    id: Mapped[int] = _pk()
    binding_uuid: Mapped[UUID] = _logical_key()
    sandbox_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    biz_type: Mapped[str] = mapped_column(String(16), nullable=False)
    biz_id: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    bound_at: Mapped[datetime] = mapped_column(
        UTCDateTime, server_default=func.now(), nullable=False
    )
    slot: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))

    __table_args__ = (
        UniqueConstraint("binding_uuid", name="uk_sandbox_binding_uuid"),
        UniqueConstraint("biz_type", "biz_id", name="uk_sandbox_binding_biz"),
        UniqueConstraint("sandbox_uuid", "slot", name="uk_sandbox_binding_slot"),
        Index("ix_sandbox_binding_sandbox", "sandbox_uuid"),
    )


class BrowserLogin(TenantOwned, Base, TimestampMixin):
    __tablename__ = "browser_login"

    id: Mapped[int] = _pk()
    login_uuid: Mapped[UUID] = _logical_key()
    user_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    site: Mapped[str] = mapped_column(String(253), nullable=False)
    sealed: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    key_version: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    captured_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
    captured_from: Mapped[UUID | None] = mapped_column(UUIDType, nullable=True)
    expires_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)

    __table_args__ = (
        UniqueConstraint("login_uuid", name="uk_browser_login_uuid"),
        UniqueConstraint("user_uuid", "site", name="uk_browser_login_site"),
    )


class BrowserHostRow(TenantOwned, Base, TimestampMixin):
    __tablename__ = "browser_host"

    id: Mapped[int] = _pk()
    host_uuid: Mapped[UUID] = _logical_key()
    sandbox_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    user_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    kind: Mapped[str] = mapped_column(String(8), nullable=False)
    started_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
    exported_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)

    __table_args__ = (
        UniqueConstraint("host_uuid", name="uk_browser_host_uuid"),
        UniqueConstraint("sandbox_uuid", name="uk_browser_host_sandbox"),
        Index("ix_browser_host_user", "user_uuid"),
        CheckConstraint("kind IN ('native','cli')", name="browser_host_kind_enum"),
    )


class TenantCapacityRow(TenantOwned, Base):
    __tablename__ = "tenant_capacity"

    id: Mapped[int] = _pk()
    running_runs: Mapped[int | None] = mapped_column(Integer, nullable=True)
    sandboxes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    storage_bytes: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    is_default: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    updated_by: Mapped[str] = mapped_column(String(64), nullable=False, default="system")
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime, server_default=func.now(), onupdate=func.now(), nullable=False
    )

    __table_args__ = (UniqueConstraint("tenant_uuid", name="uk_tenant_capacity_tenant"),)


class StorageUsageRow(TenantOwned, Base):
    __tablename__ = "storage_usage"

    id: Mapped[int] = _pk()
    user_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    bytes: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    measured_at: Mapped[datetime] = mapped_column(
        UTCDateTime, server_default=func.now(), nullable=False
    )

    __table_args__ = (UniqueConstraint("tenant_uuid", "user_uuid", name="uk_storage_usage_user"),)


class Credential(TenantOwned, Base, TimestampMixin):
    __tablename__ = "credential"

    id: Mapped[int] = _pk()
    credential_uuid: Mapped[UUID] = _logical_key()
    owner_kind: Mapped[str] = mapped_column(String(16), nullable=False)
    owner_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    agent_uuid: Mapped[UUID | None] = mapped_column(UUIDType, nullable=True)
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    sites: Mapped[list] = mapped_column(JSONType, nullable=False, default=list)
    public: Mapped[dict] = mapped_column(JSONType, nullable=False, default=dict)
    sealed: Mapped[str | None] = mapped_column(Text, nullable=True)
    enabled: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("true"), default=True
    )
    version: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("1"), default=1
    )
    created_by_uuid: Mapped[UUID | None] = mapped_column(UUIDType, nullable=True)

    def replace_secret(self, sealed: str | None, public: dict[str, Any] | None = None) -> None:
        self.sealed = sealed
        if public is not None:
            self.public = public
        self.version += 1

    def enable(self) -> None:
        self.enabled = True

    def disable(self) -> None:
        self.enabled = False

    __table_args__ = (
        UniqueConstraint("credential_uuid", name="uk_credential_uuid"),
        Index("ix_credential_owner", "owner_kind", "owner_uuid"),
        CheckConstraint("owner_kind IN ('tenant','user','agent')", name="owner_kind_enum"),
        CheckConstraint("kind IN ('ssh','token','password','env','file')", name="kind_enum"),
    )


class CredentialSlot(TenantOwned, Base, TimestampMixin):
    __tablename__ = "credential_slot"

    id: Mapped[int] = _pk()
    credential_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    owner_kind: Mapped[str] = mapped_column(String(16), nullable=False)
    owner_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    slot: Mapped[str] = mapped_column(String(320), nullable=False)

    __table_args__ = (
        UniqueConstraint("owner_kind", "owner_uuid", "slot", name="uk_credential_slot"),
        Index("ix_credential_slot_credential", "credential_uuid"),
    )


class OwnerSetting(TenantOwned, Base, TimestampMixin):
    __tablename__ = "credential_owner_setting"

    id: Mapped[int] = _pk()
    owner_kind: Mapped[str] = mapped_column(String(16), nullable=False)
    owner_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    use_shared: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("true"), default=True
    )

    __table_args__ = (
        UniqueConstraint("owner_kind", "owner_uuid", name="uk_credential_owner_setting"),
    )


class CredentialEvent(TenantOwned, Base, TimestampMixin):
    __tablename__ = "credential_event"

    id: Mapped[int] = _pk()
    event_uuid: Mapped[UUID] = _logical_key()
    credential_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    owner_kind: Mapped[str] = mapped_column(String(16), nullable=False)
    owner_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    summary: Mapped[str] = mapped_column(String(256), nullable=False)
    actor_uuid: Mapped[UUID | None] = mapped_column(UUIDType, nullable=True)

    __table_args__ = (
        UniqueConstraint("event_uuid", name="uk_credential_event_uuid"),
        Index("ix_credential_event_owner", "owner_kind", "owner_uuid", "created_at"),
    )


class HostTrust(TenantOwned, Base, TimestampMixin):
    __tablename__ = "credential_host_trust"

    id: Mapped[int] = _pk()
    host: Mapped[str] = mapped_column(String(253), nullable=False)
    port: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("22"))
    keys: Mapped[str] = mapped_column(Text, nullable=False)
    fingerprints: Mapped[list] = mapped_column(JSONType, nullable=False, default=list)
    state: Mapped[str] = mapped_column(String(16), nullable=False, server_default="trusted")
    pending_keys: Mapped[str | None] = mapped_column(Text, nullable=True)
    checked_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
    accepted_by_uuid: Mapped[UUID | None] = mapped_column(UUIDType, nullable=True)

    __table_args__ = (
        UniqueConstraint("tenant_uuid", "host", "port", name="uk_credential_host_trust"),
        CheckConstraint("state IN ('trusted','changed')", name="state_enum"),
    )

    @property
    def trusted(self) -> bool:
        return self.state == "trusted"

    def unchanged(self, at: datetime) -> None:
        self.checked_at, self.state, self.pending_keys = at, "trusted", None

    def changed(self, new_keys: str, at: datetime) -> None:
        self.checked_at, self.state, self.pending_keys = at, "changed", new_keys

    def accept(self, keys: str, fingerprints: list[str], by: UUID, at: datetime) -> None:
        self.keys, self.fingerprints, self.accepted_by_uuid = keys, fingerprints, by
        self.unchanged(at)


class CredentialUsage(TenantOwned, Base, TimestampMixin):
    __tablename__ = "credential_usage"

    id: Mapped[int] = _pk()
    credential_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    root_thread_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    first_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
    last_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)

    __table_args__ = (
        UniqueConstraint(
            "credential_uuid", "version", "root_thread_uuid", name="uk_credential_usage"
        ),
        Index("ix_credential_usage_last", "credential_uuid", "last_at"),
    )


class KeyRegistration(TenantOwned, Base, TimestampMixin):
    __tablename__ = "credential_repo_key"

    id: Mapped[int] = _pk()
    registration_uuid: Mapped[UUID] = _logical_key()
    credential_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    owner_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    instance_id: Mapped[str] = mapped_column(String(64), nullable=False)
    instance_name: Mapped[str] = mapped_column(String(100), nullable=False, default="")
    username: Mapped[str] = mapped_column(String(128), nullable=False, default="")
    remote_key_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    state: Mapped[RegistrationState] = mapped_column(String(16), nullable=False)
    error: Mapped[str | None] = mapped_column(String(256), nullable=True)
    error_text: Mapped[dict | None] = mapped_column(JSONTypeNullable, nullable=True)
    problem = SpokenText("error", "error_text", most=256)
    actor_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)

    __table_args__ = (
        UniqueConstraint("registration_uuid", name="uk_credential_repo_key_uuid"),
        UniqueConstraint(
            "credential_uuid", "version", "instance_id", name="uk_credential_repo_key"
        ),
        Index("ix_credential_repo_key_owner", "owner_uuid"),
        Index("ix_credential_repo_key_state", "state"),
        CheckConstraint("state IN ('registered','failed','delete_pending')", name="state_enum"),
    )

    def registered(self, remote_key_id: str) -> None:
        self.state, self.problem, self.remote_key_id = "registered", None, remote_key_id

    def failed(self, reason: str) -> None:
        self.state, self.problem = "failed", reason

    def delete_pending(self, reason: str) -> None:
        self.state, self.problem = "delete_pending", reason


class AgentBot(TenantOwned, Base, TimestampMixin):
    __tablename__ = "agent_bot"

    id: Mapped[int] = _pk()
    bot_uuid: Mapped[UUID] = _logical_key()
    agent_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    channel: Mapped[str] = mapped_column(String(32), nullable=False)
    created_by_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)

    __table_args__ = (
        UniqueConstraint("bot_uuid", name="uk_agent_bot_uuid"),
        UniqueConstraint("agent_uuid", "channel", name="uk_agent_bot_channel"),
    )


class BotConversation(TenantOwned, Base, TimestampMixin):
    __tablename__ = "bot_conversation"

    id: Mapped[int] = _pk()
    conversation_uuid: Mapped[UUID] = _logical_key()
    chat_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    bot_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    chat_kind: Mapped[str] = mapped_column(String(16), nullable=False)
    uid: Mapped[UUID | None] = mapped_column(UUIDType, nullable=True)
    thread_uuid: Mapped[UUID | None] = mapped_column(UUIDType, nullable=True)
    run_uuid: Mapped[UUID | None] = mapped_column(UUIDType, nullable=True)
    batch_uuid: Mapped[UUID | None] = mapped_column(UUIDType, nullable=True)
    asking: Mapped[dict | None] = mapped_column(JSONTypeNullable, nullable=True)
    told: Mapped[list[str]] = mapped_column(JSONType, nullable=False, default=list)
    live: Mapped[dict | None] = mapped_column(JSONTypeNullable, nullable=True)
    last_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    next_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    lease_until: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))

    __table_args__ = (
        UniqueConstraint("conversation_uuid", name="uk_bot_conversation_uuid"),
        UniqueConstraint("chat_uuid", name="uk_bot_conversation_chat"),
        Index("ix_bot_conversation_next", "next_at"),
        Index("ix_bot_conversation_lease", "lease_until"),
    )


class BotInbox(TenantOwned, Base):
    __tablename__ = "bot_inbox"

    id: Mapped[int] = _pk()
    inbox_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    chat_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    uid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    sender_name: Mapped[str] = mapped_column(Text, nullable=False, default="")
    text: Mapped[str] = mapped_column(Text, nullable=False)
    skipped: Mapped[list[str]] = mapped_column(JSONType, nullable=False, default=list)
    batch_uuid: Mapped[UUID | None] = mapped_column(UUIDType, nullable=True)
    received_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
    handled_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)

    __table_args__ = (
        UniqueConstraint("inbox_uuid", name="uk_bot_inbox_uuid"),
        Index("ix_bot_inbox_chat", "chat_uuid", "handled_at"),
        Index("ix_bot_inbox_handled", "handled_at"),
    )


type ReminderKind = Literal["waiting", "ended"]
type ReminderStatus = Literal["pending", "sent", "skipped"]
type ReminderReason = Literal[
    "merged", "off", "handled", "seen", "gone", "no_bot", "refused", "expired"
]


class Reminder(TenantOwned, Base, TimestampMixin):
    __tablename__ = "reminder"

    id: Mapped[int] = _pk()
    reminder_uuid: Mapped[UUID] = _logical_key()
    kind: Mapped[ReminderKind] = mapped_column(String(16), nullable=False)
    subject_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    run_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    thread_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    user_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    status: Mapped[ReminderStatus] = mapped_column(
        String(16), nullable=False, server_default="pending"
    )
    reason: Mapped[ReminderReason | None] = mapped_column(String(16), nullable=True)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    next_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    lease_until: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)

    __table_args__ = (
        UniqueConstraint("reminder_uuid", name="uk_reminder_uuid"),
        UniqueConstraint("subject_uuid", name="uk_reminder_subject"),
        Index("ix_reminder_next", "next_at"),
        Index("ix_reminder_lease", "lease_until"),
        Index("ix_reminder_created", "created_at"),
    )


class ReminderSetting(TenantOwned, Base, TimestampMixin):
    __tablename__ = "reminder_setting"

    id: Mapped[int] = _pk()
    user_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    waiting: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    ended: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))

    default_channels: Mapped[list[str] | None] = mapped_column(JSONTypeNullable, nullable=True)
    quiet_hours: Mapped[dict[str, str] | None] = mapped_column(JSONTypeNullable, nullable=True)

    __table_args__ = (
        UniqueConstraint("tenant_uuid", "user_uuid", name="uk_reminder_setting_user"),
    )


type PauseReason = Literal["owner", "once_done", "agent_gone", "device_gone"]


class ScheduledTask(TenantOwned, Base, TimestampMixin):
    __tablename__ = "scheduled_task"

    id: Mapped[int] = _pk()
    task_uuid: Mapped[UUID] = _logical_key()
    user_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    agent_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    device_uuid: Mapped[UUID | None] = mapped_column(UUIDType, nullable=True)
    workspace_dir: Mapped[str] = mapped_column(String(WORKSPACE_DIR_MAX), nullable=False)
    instructions: Mapped[str] = mapped_column(Text, nullable=False)
    model: Mapped[str | None] = mapped_column(String(128), nullable=True)
    approval_mode: Mapped[ApprovalMode | None] = mapped_column(String(16), nullable=True)
    time_rule: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False)
    timezone: Mapped[str] = mapped_column(String(64), nullable=False)
    notice: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False)
    paused_because: Mapped[PauseReason | None] = mapped_column(String(16), nullable=True)
    next_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    failed_notice_uuid: Mapped[UUID | None] = mapped_column(UUIDType, nullable=True)

    def enable(self, next_at: datetime) -> None:
        self.enabled, self.paused_because, self.next_at = True, None, next_at

    def pause(self, reason: PauseReason) -> None:
        self.enabled, self.paused_because, self.next_at = False, reason, None

    def advance(self, next_at: datetime | None) -> None:
        if next_at is None:
            self.pause("once_done")
        else:
            self.next_at = next_at

    __table_args__ = (
        UniqueConstraint("task_uuid", name="uk_scheduled_task_uuid"),
        Index("ix_scheduled_task_next", "next_at", postgresql_where=text("next_at IS NOT NULL")),
        Index("ix_scheduled_task_user", "tenant_uuid", "user_uuid", "id"),
    )


type FireTrigger = Literal["due", "manual", "try"]
type FireStatus = Literal[
    "pending", "running", "waiting", "done", "failed", "not_started", "skipped", "cancelled"
]
type FireReason = Literal[
    "busy",
    "waiting",
    "no_access",
    "device_offline",
    "agent_gone",
    "device_gone",
    "bad_settings",
    "system_busy",
    "run_failed",
]
FIRE_OPEN: tuple[FireStatus, ...] = ("pending", "running", "waiting")


class TaskFire(TenantOwned, Base, TimestampMixin):
    __tablename__ = "scheduled_task_fire"

    id: Mapped[int] = _pk()
    fire_uuid: Mapped[UUID] = _logical_key()
    task_uuid: Mapped[UUID | None] = mapped_column(UUIDType, nullable=True)
    user_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    trigger: Mapped[FireTrigger] = mapped_column(String(16), nullable=False)
    due_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
    merged: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    status: Mapped[FireStatus] = mapped_column(String(16), nullable=False, server_default="pending")
    reason: Mapped[FireReason | None] = mapped_column(String(32), nullable=True)
    thread_uuid: Mapped[UUID | None] = mapped_column(UUIDType, nullable=True)
    run_uuid: Mapped[UUID | None] = mapped_column(UUIDType, nullable=True)
    notified: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    next_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    lease_until: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)

    @property
    def is_open(self) -> bool:
        return self.status in FIRE_OPEN

    @property
    def is_trial(self) -> bool:
        return self.trigger == "try"

    def opened(self, run_uuid: UUID) -> None:
        self.run_uuid, self.status = run_uuid, "running"
        self.next_at = self.lease_until = None

    def waiting(self) -> None:
        self.status = "waiting"

    def resumed(self) -> None:
        self.status = "running"

    def settle(self, status: FireStatus, reason: FireReason | None, at: datetime) -> None:
        self.status, self.reason, self.finished_at = status, reason, at
        self.next_at = self.lease_until = None

    __table_args__ = (
        UniqueConstraint("fire_uuid", name="uk_task_fire_uuid"),
        UniqueConstraint("task_uuid", "due_at", name="uk_task_fire_due"),
        UniqueConstraint("thread_uuid", name="uk_task_fire_thread"),
        Index(
            "uk_task_fire_open",
            "task_uuid",
            unique=True,
            postgresql_where=text("status IN ('pending','running','waiting')"),
        ),
        Index("ix_task_fire_next", "next_at", postgresql_where=text("next_at IS NOT NULL")),
        Index("ix_task_fire_task", "task_uuid", "id"),
        Index("ix_task_fire_created", "created_at"),
    )


class ToldBefore(TenantOwned, Base, TimestampMixin):
    __tablename__ = "scheduled_task_told"

    id: Mapped[int] = _pk()
    task_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    key: Mapped[str] = mapped_column(String(200), nullable=False)
    last_seen_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)

    __table_args__ = (
        UniqueConstraint("task_uuid", "key", name="uk_task_told_key"),
        Index("ix_task_told_seen", "last_seen_at"),
    )


type NotificationKind = Literal["result", "waiting", "failed", "paused"]
type DeliveryStatus = Literal["pending", "accepted", "delivered", "failed", "skipped", "merged"]
type DeliveryReason = Literal["quiet", "no_bot", "refused", "undelivered", "seen", "expired"]


class Notification(TenantOwned, Base, TimestampMixin):
    __tablename__ = "notification"

    id: Mapped[int] = _pk()
    notification_uuid: Mapped[UUID] = _logical_key()
    user_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    agent_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    kind: Mapped[NotificationKind] = mapped_column(String(16), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    items: Mapped[list[dict[str, str]]] = mapped_column(SpokenJSON, nullable=False)
    source_uuid: Mapped[UUID | None] = mapped_column(UUIDType, nullable=True)
    thread_uuid: Mapped[UUID | None] = mapped_column(UUIDType, nullable=True)
    link: Mapped[str | None] = mapped_column(String(200), nullable=True)
    subject_uuid: Mapped[UUID | None] = mapped_column(UUIDType, nullable=True)
    sent_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    read_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    settled_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)

    @property
    def dealt_with(self) -> bool:
        return self.read_at is not None or self.settled_at is not None

    def add(self, item: dict[str, str]) -> None:
        self.items = [*self.items, item]

    def settle(self, at: datetime) -> None:
        self.settled_at = self.settled_at or at

    __table_args__ = (
        UniqueConstraint("notification_uuid", name="uk_notification_uuid"),
        UniqueConstraint("subject_uuid", name="uk_notification_subject"),
        Index(
            "uk_notification_open",
            "source_uuid",
            unique=True,
            postgresql_where=text("sent_at IS NULL"),
        ),
        Index("ix_notification_source", "source_uuid"),
        Index("ix_notification_user", "tenant_uuid", "user_uuid", "id"),
        Index("ix_notification_created", "created_at"),
    )


class NotificationDelivery(TenantOwned, Base, TimestampMixin):
    __tablename__ = "notification_delivery"

    id: Mapped[int] = _pk()
    delivery_uuid: Mapped[UUID] = _logical_key()
    notification_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    channel: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[DeliveryStatus] = mapped_column(
        String(16), nullable=False, server_default="pending"
    )
    reason: Mapped[DeliveryReason | None] = mapped_column(String(32), nullable=True)
    problem: Mapped[str | None] = mapped_column(Text, nullable=True)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    next_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    lease_until: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)

    def settle(
        self, status: DeliveryStatus, reason: DeliveryReason | None = None, problem: str = ""
    ) -> None:
        self.status, self.reason, self.problem = status, reason, problem or None
        self.next_at = self.lease_until = None

    def again(self, at: datetime, reason: DeliveryReason | None = None) -> None:
        self.reason, self.next_at, self.lease_until = reason, at, None

    __table_args__ = (
        UniqueConstraint("delivery_uuid", name="uk_delivery_uuid"),
        UniqueConstraint("notification_uuid", "channel", name="uk_delivery_channel"),
        Index("ix_delivery_next", "next_at", postgresql_where=text("next_at IS NOT NULL")),
        Index("ix_delivery_created", "created_at"),
    )


class DescriptionSubject(TenantOwned, Base, TimestampMixin):
    __tablename__ = "description_subject"

    id: Mapped[int] = _pk()
    subject_uuid: Mapped[UUID] = _logical_key()
    kind: Mapped[DescriptionKind] = mapped_column(String(16), nullable=False)
    target: Mapped[str] = mapped_column(String(200), nullable=False)
    grp: Mapped[str] = mapped_column(String(100), nullable=False)
    current_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)

    __table_args__ = (
        UniqueConstraint("subject_uuid", name="uk_description_subject_uuid"),
        UniqueConstraint("tenant_uuid", "kind", "target", name="uk_description_subject_target"),
        Index("ix_description_subject_grp", "tenant_uuid", "grp"),
    )


class DescriptionQuestion(TenantOwned, Base, TimestampMixin):
    __tablename__ = "description_question"

    id: Mapped[int] = _pk()
    question_uuid: Mapped[UUID] = _logical_key()
    subject_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    should_use: Mapped[bool] = mapped_column(Boolean, nullable=False)
    origin: Mapped[QuestionOrigin] = mapped_column(String(16), nullable=False)

    __table_args__ = (
        UniqueConstraint("question_uuid", name="uk_description_question_uuid"),
        Index("ix_description_question_subject", "subject_uuid"),
    )


class DescriptionTest(TenantOwned, Base, TimestampMixin):
    __tablename__ = "description_test"

    id: Mapped[int] = _pk()
    test_uuid: Mapped[UUID] = _logical_key()
    subject_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    description_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    material: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False)
    state: Mapped[DescriptionState] = mapped_column(
        String(16), nullable=False, server_default="queued"
    )
    problem: Mapped[DescriptionProblem | None] = mapped_column(String(32), nullable=True)
    answers: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False, default=dict)
    suggestion: Mapped[str | None] = mapped_column(Text, nullable=True)
    suggestion_state: Mapped[SuggestionState] = mapped_column(
        String(16), nullable=False, server_default="none"
    )
    suggestion_answers: Mapped[dict[str, Any]] = mapped_column(
        JSONType, nullable=False, default=dict
    )
    claimed_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)

    __table_args__ = (
        UniqueConstraint("test_uuid", name="uk_description_test_uuid"),
        UniqueConstraint("subject_uuid", "description_hash", name="uk_description_test_hash"),
        Index(
            "ix_description_test_open",
            "updated_at",
            postgresql_where=text("state IN ('queued', 'running') OR suggestion_state = 'wanted'"),
        ),
    )
