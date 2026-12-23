"""Instance：一台代码托管服务（c4-model/coderepo/code-instances.html 的 Instance、AccountRule、
HostCredential；表 cr_instance）。

★ 连接凭据只以 KMS 密文存（GitLab、Gitea 是管理员令牌，GitHub 是 App 的私钥）；界面只看
  持有人和末四位、到期日。
★ 连接状态：任何一次调用遇到 401、403 标「令牌失效」，连不上标「连不上」；
  之后再有调用成功就回到正常。
  不正常时写操作直接拒（writable() 为假）。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import ClassVar
from uuid import UUID

from atlas_base import uuid7
from atlas_servicekit import UTCDateTime, UUIDType
from atlas_tenancy import TenantOwned
from sqlalchemy import BigInteger, CheckConstraint, Integer, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from ..db.base import Base, Timestamps, pk
from .credential import HostCredential
from .kinds import Capability, HostKind, HumanUsernameRule

__all__ = ["AccountRule", "Health", "Instance"]


class Health(StrEnum):
    OK = "ok"
    UNAUTHORIZED = "unauthorized"
    UNREACHABLE = "unreachable"


HEALTH_TEXT = {
    Health.OK: "正常",
    Health.UNAUTHORIZED: "令牌失效",
    Health.UNREACHABLE: "连不上",
}


@dataclass(frozen=True)
class AccountRule:
    """在这个实例上建账号的规则：人的用户名和平台账号相同或用邮箱前缀；
    数字员工用前缀 + 名字、noreply 邮箱，一律外部用户。"""

    human_username: HumanUsernameRule
    agent_prefix: str
    agent_mail_domain: str


class Instance(TenantOwned, Timestamps, Base):
    __tablename__ = "cr_instance"

    id: Mapped[int] = pk()
    instance_uuid: Mapped[UUID] = mapped_column(
        UUIDType, unique=True, default=uuid7, nullable=False
    )
    kind: Mapped[str] = mapped_column(Text, nullable=False)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    #: 网页地址；GitHub 是 https://github.com/{组织}
    base_url: Mapped[str] = mapped_column(Text, nullable=False)
    #: 主机:端口，接入时从实例识别
    ssh_endpoint: Mapped[str | None] = mapped_column(Text, nullable=True)
    credential_kms: Mapped[str] = mapped_column(Text, nullable=False)
    #: 持有人和末四位，如 root ••••3f9a
    credential_hint: Mapped[str] = mapped_column(Text, nullable=False)
    credential_expires_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    github_app_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    github_installation_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    human_username_rule: Mapped[str] = mapped_column(
        Text, nullable=False, default=HumanUsernameRule.SAME_AS_ACCOUNT.value
    )
    agent_prefix: Mapped[str] = mapped_column(Text, nullable=False, default="atlas-")
    #: 数字员工邮箱域名，如 noreply.company.com（GitHub 用不到，为空）
    agent_mail_domain: Mapped[str] = mapped_column(Text, nullable=False, default="")
    health: Mapped[str] = mapped_column(Text, nullable=False, default=Health.OK.value)
    health_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    health_since: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    #: 乐观锁：每次保存 +1
    row_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_by: Mapped[str] = mapped_column(Text, nullable=False)

    __table_args__ = (
        UniqueConstraint("tenant_uuid", "base_url", name="uk_cr_instance_url"),
        CheckConstraint("kind IN ('gitlab','github','gitea')", name="kind_enum"),
        CheckConstraint("health IN ('ok','unauthorized','unreachable')", name="health_enum"),
        CheckConstraint(
            "human_username_rule IN ('same_as_account','email_prefix')", name="rule_enum"
        ),
    )
    __mapper_args__: ClassVar[dict[str, object]] = {"version_id_col": row_version}

    @property
    def credential(self) -> HostCredential:
        return HostCredential(
            secret_kms=self.credential_kms,
            hint=self.credential_hint,
            expires_at=self.credential_expires_at,
            github_app_id=self.github_app_id,
            github_installation_id=self.github_installation_id,
        )

    @credential.setter
    def credential(self, value: HostCredential) -> None:
        self.credential_kms = value.secret_kms
        self.credential_hint = value.hint
        self.credential_expires_at = value.expires_at
        self.github_app_id = value.github_app_id
        self.github_installation_id = value.github_installation_id

    @property
    def host_kind(self) -> HostKind:
        return HostKind(self.kind)

    @property
    def rule(self) -> AccountRule:
        return AccountRule(
            human_username=HumanUsernameRule(self.human_username_rule),
            agent_prefix=self.agent_prefix,
            agent_mail_domain=self.agent_mail_domain,
        )

    @property
    def health_state(self) -> Health:
        return Health(self.health)

    def can(self, cap: Capability) -> bool:
        return self.host_kind.can(cap)

    def writable(self) -> bool:
        return self.health == Health.OK.value
