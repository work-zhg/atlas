from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Any
from uuid import UUID

from atlas_base import uuid7
from atlas_servicekit import JSONTypeNullable, SpokenText, UTCDateTime, UUIDType
from atlas_tenancy import TenantOwned
from sqlalchemy import BigInteger, Boolean, CheckConstraint, Index, Integer, Text, text
from sqlalchemy.orm import Mapped, mapped_column

from ..db.base import Base, Timestamps, pk
from ..i18n import t
from .credential import HostCredential
from .kinds import Capability, HostKind, HumanUsernameRule

__all__ = ["AccountRule", "Health", "Instance"]


class Health(StrEnum):
    OK = "ok"
    UNAUTHORIZED = "unauthorized"
    UNREACHABLE = "unreachable"


HEALTH_TEXT = {
    Health.OK: t("health.ok"),
    Health.UNAUTHORIZED: t("health.unauthorized"),
    Health.UNREACHABLE: t("health.unreachable"),
}


@dataclass(frozen=True)
class AccountRule:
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
    base_url: Mapped[str] = mapped_column(Text, nullable=False)
    ssh_endpoint: Mapped[str | None] = mapped_column(Text, nullable=True)
    credential_kms: Mapped[str] = mapped_column(Text, nullable=False)
    credential_hint: Mapped[str] = mapped_column(Text, nullable=False)
    credential_expires_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    github_app_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    github_installation_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    human_username_rule: Mapped[str] = mapped_column(
        Text, nullable=False, default=HumanUsernameRule.SAME_AS_ACCOUNT.value
    )
    agent_prefix: Mapped[str] = mapped_column(Text, nullable=False, default="atlas-")
    agent_mail_domain: Mapped[str] = mapped_column(Text, nullable=False, default="")
    health: Mapped[str] = mapped_column(Text, nullable=False, default=Health.OK.value)
    health_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    health_reason_text: Mapped[dict[str, Any] | None] = mapped_column(JSONTypeNullable)
    problem = SpokenText("health_reason", "health_reason_text")
    health_since: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    row_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_by: Mapped[str] = mapped_column(Text, nullable=False)
    provided: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    org: Mapped[str | None] = mapped_column(Text, nullable=True)
    everyone_team: Mapped[str | None] = mapped_column(Text, nullable=True)

    __table_args__ = (
        Index(
            "uk_cr_instance_url",
            "tenant_uuid",
            "base_url",
            unique=True,
            postgresql_where=text("NOT provided"),
        ),
        Index(
            "uk_cr_instance_provided",
            "tenant_uuid",
            unique=True,
            postgresql_where=text("provided"),
        ),
        CheckConstraint("kind IN ('gitlab','github','gitea')", name="kind_enum"),
        CheckConstraint("health IN ('ok','unauthorized','unreachable')", name="health_enum"),
        CheckConstraint(
            "human_username_rule IN ('same_as_account','email_prefix')", name="rule_enum"
        ),
    )
    __mapper_args__ = {"version_id_col": row_version}  # noqa: RUF012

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
    def title(self) -> str:
        return t("instance.provided") if self.provided else self.name

    @property
    def health_state(self) -> Health:
        return Health(self.health)

    def can(self, cap: Capability) -> bool:
        return self.host_kind.can(cap)

    def writable(self) -> bool:
        return self.health == Health.OK.value
