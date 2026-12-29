from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from uuid import UUID

from atlas_base import utcnow, uuid7
from atlas_servicekit import UTCDateTime, UUIDType
from atlas_tenancy import TenantOwned
from sqlalchemy import Boolean, CheckConstraint, Index, Text, text
from sqlalchemy.orm import Mapped, mapped_column

from ..db.base import Base, Timestamps, pk

__all__ = ["ACTIVE_STATES", "Account", "LinkState"]


class LinkState(StrEnum):
    LINKED = "linked"
    INVITED = "invited"
    REJECTED = "rejected"


ACTIVE_STATES = (LinkState.LINKED.value, LinkState.INVITED.value)
_ACTIVE_SQL = "state IN ('linked','invited')"


class Account(TenantOwned, Timestamps, Base):
    __tablename__ = "cr_account"

    id: Mapped[int] = pk()
    account_uuid: Mapped[UUID] = mapped_column(UUIDType, unique=True, default=uuid7, nullable=False)
    instance_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    remote_user_id: Mapped[str] = mapped_column(Text, nullable=False)
    username: Mapped[str] = mapped_column(Text, nullable=False)
    subject_uid: Mapped[str] = mapped_column(Text, nullable=False)
    state: Mapped[str] = mapped_column(Text, nullable=False)
    created_by_platform: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    linked_by: Mapped[str | None] = mapped_column(Text, nullable=True)
    linked_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    token_kms: Mapped[str | None] = mapped_column(Text, nullable=True)
    token_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    suspended: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )

    __table_args__ = (
        Index(
            "uk_cr_account_remote",
            "instance_uuid",
            "remote_user_id",
            unique=True,
            postgresql_where=text(_ACTIVE_SQL),
        ),
        Index(
            "uk_cr_account_subject",
            "instance_uuid",
            "subject_uid",
            unique=True,
            postgresql_where=text(_ACTIVE_SQL),
        ),
        Index(
            "uk_cr_account_rejected",
            "instance_uuid",
            "remote_user_id",
            "subject_uid",
            unique=True,
            postgresql_where=text("state = 'rejected'"),
        ),
        Index("ix_cr_account_subject_uid", "subject_uid"),
        CheckConstraint("state IN ('linked','invited','rejected')", name="state_enum"),
    )

    @property
    def link_state(self) -> LinkState:
        return LinkState(self.state)

    def is_active(self) -> bool:
        return self.state in ACTIVE_STATES

    def invite_accepted(self) -> None:
        self.state = LinkState.LINKED.value
        self.linked_at = utcnow()
