"""Account：一条账号对应（表 cr_account）。

c4-model/coderepo/code-accounts.html 的 Account、LinkState。

「公司 GitLab 上的 101 号用户 = 用户中心的周景行」。实例不知道它上面的账号是平台上的谁，
只能由本系统记。用户名、邮箱、是否停用都以实例为准，每次现取，这里的用户名只是关联时的快照，
用来显示。

    已关联   确认过就是他
    已邀请   GitHub 邀请等对方接受；再看这个账号时查一次邀请状态，接受了就改成已关联
    已否认   管理员确认过不是他，记下来免得下次又成了候选
"""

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


#: 算「他在这个实例上的账号」的状态
ACTIVE_STATES = (LinkState.LINKED.value, LinkState.INVITED.value)
_ACTIVE_SQL = "state IN ('linked','invited')"


class Account(TenantOwned, Timestamps, Base):
    __tablename__ = "cr_account"

    id: Mapped[int] = pk()
    account_uuid: Mapped[UUID] = mapped_column(UUIDType, unique=True, default=uuid7, nullable=False)
    #: 所属实例（实例领域的 cr_instance）
    instance_uuid: Mapped[UUID] = mapped_column(UUIDType, nullable=False)
    #: 实例上的用户 id
    remote_user_id: Mapped[str] = mapped_column(Text, nullable=False)
    #: 关联时的用户名快照，只用来显示
    username: Mapped[str] = mapped_column(Text, nullable=False)
    #: 平台成员（人或数字员工）；已否认时是被否认的那个成员
    subject_uid: Mapped[str] = mapped_column(Text, nullable=False)
    state: Mapped[str] = mapped_column(Text, nullable=False)
    created_by_platform: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    #: 确认、关联、否认的人
    linked_by: Mapped[str | None] = mapped_column(Text, nullable=True)
    linked_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)

    __table_args__ = (
        # 一个实例账号只对一个成员；一个成员在一个实例上只有一个账号（已关联、已邀请时）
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
        # 同一对只否认一次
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
